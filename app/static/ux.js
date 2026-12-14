/* Interaction helpers: same-origin saves, explicit source context, personal brief. */
'use strict';
const drafts = new PunktDrafts({onChange:refreshDraftStatus,isDeleted:id=>isDeletedDocument(id)});
const pendingChatRequests = new Map();
const pendingReviewWrites = new Map();
const reviewWriteQueues = new Map();
const reviewTokens = new Map();
const chatRequestErrors = new Map();
const chatRequestErrorCodes = new Map();
let latestUploadSequence = 0;
let pendingNewUpload = null;
const navigationState = {scrollIntent:0,pane:'analysis',returnToAnalysis:null,sidebarOpen:false,sidebarReturn:null,modalReturn:null};

function isCompactLayout(){return typeof window.matchMedia==='function'&&window.matchMedia('(max-width: 800px)').matches;}
function workspaceFocusTarget(){return canFocus($('inspector'))?$('inspector'):canFocus($('document-title'))?$('document-title'):$('main');}
function focusWorkspaceContent(){if(state.tab==='chat'&&canFocus($(state.chatProvider==='sol'?'sol-chat-input':'chat-input')))focusComposer();else workspaceFocusTarget()?.focus({preventScroll:true});}
const sidebarView={library:false,libraryTop:0,contractTop:0,libraryFocus:null};
function syncSidebarContext(){
  const panel=$('sidebar-workspace'),library=$('document-library'),id=state.current?.id||'';
  $('sidebar')?.classList?.toggle('workspace-active',Boolean(id));
  const changed=Boolean(panel&&panel.dataset.documentId!==id);
  if(changed){panel.dataset.documentId=id;sidebarView.library=!id;sidebarView.contractTop=0;const body=$('sidebar-body');if(body)body.scrollTop=id?0:sidebarView.libraryTop;}
  const showLibrary=!id||sidebarView.library;
  if(panel){panel.hidden=!id||showLibrary;panel.inert=!id||showLibrary;}
  if(library){library.hidden=!showLibrary;library.open=showLibrary;}
  if($('current-contract'))$('current-contract').hidden=!id;
  if($('library-back'))$('library-back').hidden=!id;
  if($('new-document'))$('new-document').hidden=Boolean(id&&!showLibrary);
  $('document-switcher')?.setAttribute('aria-expanded',String(showLibrary&&Boolean(id)));
  const marker=$('mobile-demo-marker');if(marker){marker.hidden=!(state.health?.preview||state.current?.synthetic);marker.textContent=state.health?.preview?'Демо':'Учебный пример';}
}
function setLibraryOpen(open,{focus=true}={}){
  const body=$('sidebar-body'),wasOpen=sidebarView.library||!state.current;
  if(Boolean(open)!==wasOpen){
    if(wasOpen){sidebarView.libraryTop=body?.scrollTop||0;sidebarView.libraryFocus=focusedControl($('document-library'));}
    else sidebarView.contractTop=body?.scrollTop||0;
  }
  sidebarView.library=Boolean(open);syncSidebarContext();
  if(body)body.scrollTop=sidebarView.library?sidebarView.libraryTop:sidebarView.contractTop;
  if(focus){if(sidebarView.library){focusLibraryControl();}else $('document-switcher')?.focus({preventScroll:true});}
}
function libraryControlVisible(element){
  const body=$('sidebar-body');if(!canFocus(element))return false;
  if(!element.getBoundingClientRect||!body?.getBoundingClientRect)return true;
  const rect=element.getBoundingClientRect(),clip=body.getBoundingClientRect();
  return rect.bottom>rect.top&&rect.top>=clip.top&&rect.bottom<=clip.bottom;
}
function focusLibraryControl(){
  const library=$('document-library'),snapshot=sidebarView.libraryFocus;
  const preferred=snapshot?.id?$(snapshot.id):snapshot?.element;
  const current=$(`document-item-${state.current?.id}`);
  const visible=[preferred,current,...(library?.querySelectorAll('button,input,[tabindex]')||[])].find(libraryControlVisible);
  if(visible){if(visible===preferred&&snapshot)restoreControl(snapshot,library,visible);else visible.focus({preventScroll:true});}
  else {const search=$('document-search');revealInScrollOwners(search);search?.focus({preventScroll:true});}
}
function activateWorkspaceNavigation(select,{chooseIssue=false}={}){
  select();
  if(chooseIssue&&isCompactLayout()){const target=$('report-section');revealInScrollOwners(target);target?.focus({preventScroll:true});return;}
  setSidebarOpen(false,{focus:false});focusWorkspaceContent();
}
function handleSidebarEscape(event){
  if(event.key!=='Escape'||event.defaultPrevented||$('modal')?.open||navigationState.pane==='document')return;
  if(sidebarView.library&&state.current){event.preventDefault();setLibraryOpen(false);return;}
  closeContextOnEscape(event);if(event.defaultPrevented)return;
  if(navigationState.sidebarOpen){event.preventDefault();setSidebarOpen(false);}
}
function focusDocumentOwner(element){
  if(!element)return null;
  if($('workspace')?.contains(element))return state.current?.id||null;
  if($('modal-content')?.contains(element))return $('modal')?.dataset.documentId||null;
  return null;
}
function focusedControl(container){
  const el=document.activeElement;
  if(!el||!container?.contains(el))return null;
  const card=el.closest?.('[data-finding-id], [data-edit-id], [data-sol-finding-id]');
  return {element:el,documentId:focusDocumentOwner(el),id:el.id,label:el.getAttribute?.('aria-label'),tag:el.tagName,text:el.textContent,
    solFindingId:card?.dataset.solFindingId,findingId:card?.dataset.findingId,editId:card?.dataset.editId,
    start:el.selectionStart,end:el.selectionEnd};
}
function canFocus(el){return Boolean(el?.isConnected&&!el.disabled&&!el.closest?.('[hidden], [inert]')&&(!el.getClientRects||el.getClientRects().length));}
function restoreControl(snapshot,container,fallback=null){
  if(!snapshot)return false;
  let target=canFocus(snapshot.element)?snapshot.element:null;
  if(!target&&snapshot.id)target=$(snapshot.id);
  let scope=container;
  if(snapshot.findingId)scope=container?.querySelector(`[data-finding-id="${CSS.escape(snapshot.findingId)}"]`)||scope;
  if(snapshot.solFindingId)scope=container?.querySelector(`[data-sol-finding-id="${CSS.escape(snapshot.solFindingId)}"]`)||scope;
  if(snapshot.editId)scope=container?.querySelector(`[data-edit-id="${CSS.escape(snapshot.editId)}"]`)||scope;
  if(!canFocus(target)&&scope){
    const controls=[...scope.querySelectorAll('button, input, textarea, select, a[href], [tabindex]')];
    target=controls.find(el=>el.tagName===snapshot.tag&&snapshot.label&&el.getAttribute('aria-label')===snapshot.label)
      ||controls.find(el=>el.tagName===snapshot.tag&&snapshot.text&&el.textContent===snapshot.text);
  }
  if(!canFocus(target))target=fallback;
  if(!canFocus(target))return false;
  target.focus({preventScroll:true});
  if(target.setSelectionRange&&snapshot.start!=null){try{target.setSelectionRange(snapshot.start,snapshot.end);}catch{/* Non-text input. */}}
  return true;
}
function workspaceScrollScope(){return state.current?JSON.stringify([state.current.id,state.current.source_revision]):null;}
function workspaceScrollRecord(){const scope=workspaceScrollScope();if(!scope)return null;if(state.workspaceReading?.scope!==scope)state.workspaceReading={scope,tabs:{}};return state.workspaceReading;}
function workspaceScrollKey(){const identity=$('inspector')?.dataset.reportReadingIdentity;return identity?`${state.tab}:${identity}`:state.tab;}
function captureWorkspaceScroll(){const w=$('workspace'),scope=workspaceScrollScope();if(!w||!scope||w.dataset.scrollScope!==scope||w.dataset.scrollTab!==state.tab||w.dataset.scrollReading!==workspaceScrollKey())return;workspaceScrollRecord().tabs[workspaceScrollKey()]=w.scrollTop||0;}
function scrollOwner(el){if(!el||typeof getComputedStyle!=='function')return false;const overflow=getComputedStyle(el).overflowY;return (/^(auto|scroll)$/.test(overflow)||(el===document.scrollingElement&&!/^(hidden|clip)$/.test(overflow)))&&el.scrollHeight>el.clientHeight;}
function scrollToPosition(el,top){if(typeof getComputedStyle==='function'){const mode=getComputedStyle(el).overflowY;if(/^(hidden|clip)$/.test(mode)||(!/^(auto|scroll)$/.test(mode)&&el!==document.scrollingElement))return;}if(el.scrollTo)el.scrollTo({top,behavior:'instant'});else el.scrollTop=top;}
function restoreWorkspaceScroll(value){const w=$('workspace'),record=workspaceScrollRecord();if(!w||!record)return;w.dataset.scrollScope=record.scope;w.dataset.scrollTab=state.tab;w.dataset.scrollReading=workspaceScrollKey();if(typeof getComputedStyle==='function'&&/^(auto|scroll)$/.test(getComputedStyle(w).overflowY))scrollToPosition(w,Number.isFinite(value)?value:record.tabs[workspaceScrollKey()]||0);}
function revealInScrollOwners(target){if(!target||typeof getComputedStyle!=='function')return;for(let pass=0;pass<2;pass++)for(let p=target.parentElement;p;p=p.parentElement){if(!scrollOwner(p))continue;const r=target.getBoundingClientRect(),q=p.getBoundingClientRect(),root=p===document.scrollingElement,top=root?0:Math.max(0,q.top+p.clientTop),bottom=root?window.innerHeight:Math.min(window.innerHeight,q.top+p.clientTop+p.clientHeight);if(r.bottom>bottom)scrollToPosition(p,p.scrollTop+r.bottom-bottom);else if(r.top<top)scrollToPosition(p,p.scrollTop-(top-r.top));}}
function keepActiveTabVisible(){
  const active=$(`tab-${state.tab}`),tabs=$('analysis-tabs');if(!active||!tabs)return;
  const left=active.offsetLeft-tabs.offsetLeft,right=left+active.offsetWidth;
  if(left<tabs.scrollLeft)tabs.scrollLeft=left;else if(right>tabs.scrollLeft+tabs.clientWidth)tabs.scrollLeft=right-tabs.clientWidth;
}
function syncWorkspaceLayout(){
  const compact=isCompactLayout(),documentPane=$('document-pane'),analysisPane=$('analysis-pane');
  if(!documentPane||!analysisPane)return;
  const docs=workspaceRoute()==='documents',peek=navigationState.pane==='document',visible=peek||(!compact&&docs);
  $('workspace')?.classList.toggle('source-visible',visible);
  documentPane.hidden=!visible;
  $('source-peek-toggle')?.setAttribute('aria-expanded',String(visible));
  if($('source-peek-toggle'))$('source-peek-toggle').hidden=!compact&&docs;
  if($('close-source-peek'))$('close-source-peek').hidden=!peek||(!compact&&docs);
  for(const el of document.querySelectorAll('.document-header, .context-bar, #progress-region, #task-tabs, #workspace-switch, .mobile-bar'))el.inert=compact&&peek;
  if($('sidebar'))$('sidebar').inert=compact&&(peek||!navigationState.sidebarOpen);
  if(compact&&peek){documentPane.setAttribute('role','dialog');documentPane.setAttribute('aria-modal','true');analysisPane.inert=true;}else{documentPane.removeAttribute('role');documentPane.removeAttribute('aria-modal');analysisPane.inert=false;}
  if($('show-document-actions'))$('show-document-actions').hidden=!compact||navigationState.pane!=='document';
  analysisPane.hidden=compact&&navigationState.pane!=='analysis';
  for(const [id,pane] of [['show-analysis','analysis'],['show-document','document']]){
    $(id)?.setAttribute('aria-pressed',String(navigationState.pane===pane));
    $(id)?.classList.toggle('active',navigationState.pane===pane);
  }
  keepActiveTabVisible();
}
function showWorkspacePane(pane,{restore=true,focus=false}={}){
  if(!['analysis','document'].includes(pane))return;
  if(pane==='document'&&navigationState.pane!=='document'){
    captureWorkspaceScroll();navigationState.returnToAnalysis={documentId:state.current?.id,sourceRevision:state.current?.source_revision,outerTop:$('workspace')?.scrollTop||0,tab:state.tab,reportIdentity:$('inspector')?.dataset.reportReadingIdentity,y:window.scrollY||0,scrollTop:$('inspector')?.scrollTop||0,focus:focusedControl($('workspace'))};
  }
  const scrollIntent=++navigationState.scrollIntent;
  navigationState.pane=pane;syncWorkspaceLayout();
  const previous=navigationState.returnToAnalysis;
  if(!isCompactLayout()){if(pane==='analysis'&&restore&&previous?.documentId===state.current?.id&&previous.sourceRevision===state.current?.source_revision&&previous.reportIdentity===$('inspector')?.dataset.reportReadingIdentity){scrollToPosition($('inspector'),previous.scrollTop);restoreWorkspaceScroll(previous.outerTop);if(focus)(canFocus(previous.focus?.element)?previous.focus.element:workspaceFocusTarget())?.focus({preventScroll:true});}return;}
  requestAnimationFrame(()=>{
    if(pane!==navigationState.pane||scrollIntent!==navigationState.scrollIntent||!isCompactLayout())return;
    if(pane==='analysis'&&restore&&previous?.documentId===state.current?.id&&previous.sourceRevision===state.current?.source_revision&&previous.reportIdentity===$('inspector')?.dataset.reportReadingIdentity&&previous.tab===state.tab){
      scrollToPosition($('inspector'),previous.scrollTop);restoreWorkspaceScroll(previous.outerTop);window.scrollTo({top:previous.y,behavior:'instant'});
      if(focus)(canFocus(previous.focus?.element)?previous.focus.element:workspaceFocusTarget())?.focus({preventScroll:true});
    }else{
      if(focus)(pane==='analysis'?workspaceFocusTarget():$('viewer-mode-text'))?.focus({preventScroll:true});
    }
  });
}
function showDocumentActions(){
  if(!isCompactLayout()||navigationState.pane!=='document')return;
  showWorkspacePane('analysis',{focus:false});setLibraryOpen(false,{focus:false});setSidebarOpen(true,{focus:false});
  const actions=$('context-toggle')||$('document-title');revealInScrollOwners(actions);actions?.focus({preventScroll:true});
}

function setSidebarOpen(open,{focus=true}={}){
  const sidebar=$('sidebar'),compact=isCompactLayout();if(!sidebar)return;
  const wasOpen=navigationState.sidebarOpen;navigationState.sidebarOpen=Boolean(open&&compact);
  if(navigationState.sidebarOpen&&!wasOpen){navigationState.sidebarReturn=document.activeElement;navigationState.sidebarReturnDocumentId=focusDocumentOwner(document.activeElement);}
  if($('main'))$('main').inert=navigationState.sidebarOpen;
  if(!navigationState.sidebarOpen&&compact&&sidebar.contains(document.activeElement))$('toggle-sidebar')?.focus({preventScroll:true});
  sidebar.inert=compact&&!navigationState.sidebarOpen;sidebar.classList.toggle('open',navigationState.sidebarOpen);
  sidebar.setAttribute('aria-hidden',String(compact&&!navigationState.sidebarOpen));
  if(navigationState.sidebarOpen){sidebar.setAttribute('role','dialog');sidebar.setAttribute('aria-modal','true');}
  else{sidebar.removeAttribute('role');sidebar.removeAttribute('aria-modal');}
  $('toggle-sidebar')?.setAttribute('aria-expanded',String(navigationState.sidebarOpen));
  $('toggle-sidebar')?.setAttribute('aria-label',navigationState.sidebarOpen?'Закрыть документы':'Показать документы');
  if($('sidebar-backdrop'))$('sidebar-backdrop').hidden=!navigationState.sidebarOpen;
  if($('main'))$('main').inert=navigationState.sidebarOpen;
  if(focus&&navigationState.sidebarOpen){const target=sidebarView.library||!state.current?$('document-search'):$(`route-${workspaceRoute()}`)||$('document-switcher');revealInScrollOwners(target);target?.focus({preventScroll:true});}
  else if(focus&&wasOpen){const target=canFocus(navigationState.sidebarReturn)?navigationState.sidebarReturn:$('toggle-sidebar');target?.focus({preventScroll:true});}
}
function setContextOpen(open){const panel=$('context-bar'),toggle=$('context-toggle');if(panel){if(!panel.contains(toggle))panel.hidden=!open;panel.classList.toggle('expanded',open);}toggle?.setAttribute('aria-expanded',String(open));}
function closeContextOnEscape(event){
  if(event.key!=='Escape'||event.defaultPrevented||$('modal')?.open||navigationState.pane==='document'||$('context-toggle')?.getAttribute('aria-expanded')!=='true')return;
  const panel=$('context-bar'),toggle=$('context-toggle'),origin=event.target||document.activeElement;
  if(origin!==toggle&&!panel?.contains(origin))return;
  event.preventDefault();setContextOpen(false);toggle?.focus({preventScroll:true});
}
function bindSimpleNavigation(){
  $('document-switcher')?.addEventListener('click',()=>setLibraryOpen(!sidebarView.library));
  $('library-back')?.addEventListener('click',()=>setLibraryOpen(false));
  document.addEventListener('keydown',closeContextOnEscape);
  $('context-toggle')?.addEventListener('click',()=>setContextOpen($('context-toggle').getAttribute('aria-expanded')!=='true'));
  $('show-analysis')?.addEventListener('click',()=>{setSidebarOpen(false,{focus:false});showWorkspacePane('analysis',{focus:true});});
  $('show-document')?.addEventListener('click',()=>{setSidebarOpen(false,{focus:false});showWorkspacePane('document',{focus:true});});
  $('show-document-actions')?.addEventListener('click',showDocumentActions);
  $('show-document-actions')?.addEventListener('focus',()=>{navigationState.scrollIntent++;});
  $('close-sidebar')?.addEventListener('click',()=>setSidebarOpen(false));
  $('sidebar-backdrop')?.addEventListener('click',()=>setSidebarOpen(false));
  $('home-link')?.addEventListener('click',e=>{e.preventDefault();showHome();});
  $('help-button')?.addEventListener('click',()=>{setSidebarOpen(false,{focus:false});openHelp();});
  $('modal')?.addEventListener('keydown',e=>{
    const dialog=$('modal');if(!dialog.open||e.key!=='Tab')return;
    const controls=[...dialog.querySelectorAll('button, input, textarea, select, a[href], summary, [tabindex]')].filter(el=>canFocus(el)&&el.tabIndex>=0&&!el.matches?.(':disabled'));
    if(!controls.length){e.preventDefault();return;}
    const first=controls[0],last=controls.at(-1),active=document.activeElement;
    if(e.shiftKey&&(active===first||!controls.includes(active))){e.preventDefault();last.focus();}
    else if(!e.shiftKey&&(active===last||!controls.includes(active))){e.preventDefault();first.focus();}
  });
  $('modal')?.addEventListener('cancel',e=>{if(navigationState.modalBack){e.preventDefault();closeModal();}});
  $('modal')?.addEventListener('close',()=>{
    navigationState.modalBack=null;
    const fallback=state.current?workspaceFocusTarget():$('welcome-title');
    restoreControl(navigationState.modalReturn,document.body,fallback);navigationState.modalReturn=null;
  });
  $('sidebar')?.addEventListener('keydown',e=>{
    if(!navigationState.sidebarOpen||e.key!=='Tab')return;
    const controls=[...$('sidebar').querySelectorAll('button, input, textarea, select, a[href], summary, [tabindex]')].filter(el=>canFocus(el)&&el.tabIndex>=0&&!el.matches?.(':disabled'));
    const first=controls[0],last=controls.at(-1);
    if(e.shiftKey&&(document.activeElement===first||!controls.includes(document.activeElement))){e.preventDefault();last?.focus();}
    else if(!e.shiftKey&&(document.activeElement===last||!controls.includes(document.activeElement))){e.preventDefault();first?.focus();}
  });
  document.addEventListener('focusin',event=>ensureMobileFocusVisible(event.target));
  window.addEventListener('resize',()=>{setSidebarOpen(navigationState.sidebarOpen,{focus:false});syncWorkspaceLayout();});
  setSidebarOpen(false,{focus:false});syncWorkspaceLayout();
}
function showHome(){
  captureDocumentReading();captureDrafts();if(state.current)drafts.flush(state.current.id).catch(e=>toast(e.message,{error:true}));
  clearTimeout(state.poll);state.selectSequence++;state.selectionAttempt++;state.selectionRequest=null;state.selectionRenderPending=false;state.current=null;state.sourceIds=[];state.selection=null;state.renderKey='';
  navigationState.pane='analysis';navigationState.returnToAnalysis=null;savedView={};syncSidebarContext();
  try{localStorage.removeItem(STORAGE_KEY);}catch{/* View persistence is optional. */}
  setSidebarOpen(false,{focus:false});$('workspace').hidden=true;$('welcome').hidden=false;$('selection-tools').hidden=true;
  document.title='Пункт · Договор понятен';renderWelcome();renderSidebar();$('welcome-title')?.focus({preventScroll:true});window.scrollTo({top:0,behavior:'instant'});
}
function openQuestionList(){setTab('notes');$('negotiation-questions')?.focus();$('negotiation-questions')?.scrollIntoView({block:'center'});}

function openSettingsHelp(topic){
  const dialog=$('modal'),content=$('modal-content'),saved=[...content.childNodes],previous=focusedControl(dialog),wasWide=dialog.classList.contains('wide');
  openHelp(topic,{backLabel:'Назад к настройкам'});
  navigationState.modalBack=()=>{content.replaceChildren(...saved);dialog.classList.toggle('wide',wasWide);restoreControl(previous,dialog,$('modal-title'));};
}
function openHelp(topic='start',{backLabel=null}={}){
  const body=node('div',{class:'product-help'},node('ol',{class:'help-steps'},
    node('li',{},node('strong',{},'Откройте договор'),'Выберите все файлы одного договора, проверьте комплект и нажмите «Разобрать договор». Отмена ничего не отправляет; тип договора и сторону можно уточнить перед подтверждением.'),
    node('li',{},node('strong',{},'Посмотрите главное'),'В «Обзоре» — суммы, даты, сроки и обязанности. Нажмите на значение, чтобы сверить его с исходным пунктом.'),
    node('li',{},node('strong',{},'Разберите замечания'),'В «Замечаниях» выберите проверку в списке «Раздел замечаний». Для базовых замечаний можно записать своё решение. «Мои правки» доступны в том же списке.'),
    node('li',{},node('strong',{},'Спросите о непонятном'),'В «Обсуждении» можно задать вопрос. Для вопроса о фразе нажмите «Документ рядом», выделите её и нажмите «Спросить о фрагменте».'),
    node('li',{},node('strong',{},'Сохраните итог'),'В «Документах» хранятся ваши записи и список вопросов для обсуждения. «Мой итог» собирает их вместе с условиями и решениями.')));
  body.append(node('p',{class:'modal-note'},'На небольшом экране «Документ рядом» открывает исходник; «Вернуться к разбору» возвращает к результатам. Переход по цитате открывает источник.'));
  const files=node('div',{class:'details-content'},node('p',{},'Поддерживаются PDF, DOCX, TXT, PNG, JPG и TIFF. До 25 МБ на файл и до 12 файлов в одном разборе.'),node('p',{},'Пустой файл нужно заменить копией с содержимым. Если текст не читается, откройте исходник: для скана нужна чёткая фотография или распознавание; для защищённого PDF — доступная копия без пароля. Исходный файл Пункт не изменяет.'));
  body.append(node('details',{class:'details-block',open:topic==='files'},node('summary',{},'Как подготовить файл'),files));
  const model=node('div',{class:'details-content'},node('p',{},'Модель необязательна для первого разбора. Без неё доступны извлечение условий, заданные проверки и поиск цитат. Подключённая локальная модель добавляет объяснения и проекты формулировок, которые нужно проверить.'),node('ol',{},node('li',{},'Установите и откройте Ollama либо другой поддерживаемый локальный сервер.'),node('li',{},'Загрузите модель в этой программе. В Ollama список установленных моделей показывает команда ниже.'),node('li',{},'В настройках Пункта откройте «Подключение модели», укажите точное имя и нажмите «Сохранить и проверить».')),
    node('pre',{class:'help-code'},'ollama list'),node('p',{},'Если Ollama установлена, но не запущена, откройте приложение Ollama или выполните в отдельном окне терминала:'),node('pre',{class:'help-code'},'OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11434 ollama serve'),node('p',{},'Выбирайте модель по памяти вашего компьютера. Установка модели может требовать интернета и свободного места; Пункт не скачивает её автоматически.'));
  body.append(node('details',{class:'details-block',open:topic==='model'},node('summary',{},'Как подключить локальную модель'),model));
  const ocr=node('div',{class:'details-content'},node('p',{},'Распознавание нужно для сканов и фотографий. Обычные DOCX, TXT и PDF с выделяемым текстом можно открыть без него.'),node('p',{},'На Mac с установленным Homebrew выполните в терминале:'),node('pre',{class:'help-code'},'brew install tesseract tesseract-lang'),node('p',{},'На Ubuntu или Debian:'),node('pre',{class:'help-code'},'sudo apt install tesseract-ocr tesseract-ocr-rus tesseract-ocr-eng'),node('p',{},'Нужны русский и английский языки. После установки снова откройте Пункт и повторите разбор скана. Если программа уже установлена, проверьте доступные языки:'),node('pre',{class:'help-code'},'tesseract --list-langs'));
  body.append(node('details',{class:'details-block',open:topic==='ocr'},node('summary',{},'Как включить распознавание сканов'),ocr));
  body.append(node('p',{class:'modal-note'},'Отсутствие замечаний не означает, что договор безопасен: программа проверяет ограниченный набор условий. Проверяйте важные выводы по цитатам.'));
  modal('Как пользоваться Пунктом','От файла до понятного списка условий и вопросов.',body,[button(backLabel||'Понятно',closeModal,'primary')],{wide:true});
  if(topic!=='start')body.querySelector('details[open]')?.scrollIntoView({block:'start'});
}
function modelConnectionMessage(health,settings){
  if(health.mode==='rules'||health.model_check==='disabled')return 'Вы выбрали базовый разбор. Подключать модель для начала работы не требуется.';
  if(health.model_available)return `Можно задавать вопросы и готовить проекты формулировок. Модель: ${health.model||settings.model||'локальная'}.`;
  const error=String(health.model_error||'');
  if(/model_not_found|not_installed|model_missing|model_unavailable/i.test(error))return `Модель «${settings.model||health.model||''}» не найдена. Откройте программу модели, проверьте список установленных моделей и её точное имя.`;
  if(/401|403|unauthor|authentication/i.test(error))return 'Сервер модели требует ключ доступа. Проверьте настройку ключа при запуске Пункта и разрешение на доступ в программе модели.';
  if(/timeout|timed_out/i.test(error))return 'Модель не ответила вовремя. Дождитесь её загрузки в программе модели и повторите проверку.';
  if(/connection|unavailable|недоступ/i.test(error))return 'Не удалось соединиться с программой модели. Откройте Ollama или локальный сервер и проверьте адрес в дополнительных настройках. Пока можно работать в базовом режиме.';
  return 'Модель пока недоступна. Можно начать базовый разбор или открыть инструкцию по подключению.';
}
function showCoverageDetails(){
  setTab('summary');const details=$('coverage-details');if(details){details.open=true;details.scrollIntoView({block:'start'});details.querySelector('summary')?.focus();}
}
function rememberDocumentTokens(d){
  if(isDeletedDocument(d.id))return;
  const base=`/api/documents/${d.id}`;
  reviewTokens.set(base,{...d.edit_tokens});
  for(const f of arr(d.findings))reviewTokens.set(`${base}/findings/${f.id}`,{...f.edit_tokens});
  for(const e of arr(d.suggestions))reviewTokens.set(`${base}/suggestions/${e.id}`,{...e.edit_tokens});
}
function reviewWrite(documentId,path,options){
  const prior=reviewWriteQueues.get(path);
  const request=(prior?prior.catch(()=>{}):Promise.resolve()).then(async()=>{
    if(isDeletedDocument(documentId))throw new Error('Документ удалён.');
    const body=typeof options.body==='function'?options.body():structuredClone(options.body);
    if((options.method||'GET')==='PATCH'){
      const fields=Object.keys(body).filter(key=>key!=='expected');
      body.expected=body.expected||Object.fromEntries(fields.map(key=>[key,reviewTokens.get(path)?.[key]]));
      if(fields.some(key=>typeof body.expected[key]!=='string'||!body.expected[key]))throw new Error('Обновите документ: не удалось проверить версию сохраняемых данных. Ваш ввод сохранён в этом окне.');
    }
    const result=await api(path,{...options,body});
    if(isDeletedDocument(documentId))throw new Error('Документ удалён.');
    if(result.edit_tokens){const known=reviewTokens.get(path)||{};for(const key of Object.keys(body||{}))if(key!=='expected'&&result.edit_tokens[key])known[key]=result.edit_tokens[key];reviewTokens.set(path,known);}
    return result;
  });
  reviewWriteQueues.set(path,request);pendingReviewWrites.set(request,documentId);
  request.finally(()=>{pendingReviewWrites.delete(request);if(reviewWriteQueues.get(path)===request)reviewWriteQueues.delete(path);}).catch(()=>{});
  return request;
}
function sameDocumentView(id,sequence){return !isDeletedDocument(id)&&state.current?.id===id&&state.selectSequence===sequence;}
function activeModal(body){return Boolean($('modal').open&&body.isConnected);}
function draftSnapshot(d,field){
  if(field.startsWith('finding:')){const f=arr(d.findings).find(value=>value.id===field.slice(8));return f?{value:f.note||'',token:f.edit_tokens?.note}:null;}
  if(field==='questions')return {value:arr(d.questions).join('\n'),token:d.edit_tokens?.questions};
  if(field==='chat')return {value:{question:d.chat_draft?.question||'',selection:d.chat_draft?.selection||null,source_revision:d.chat_draft?.source_revision||d.source_revision,...(d.chat_draft?.client_request_id?{client_request_id:d.chat_draft.client_request_id}:{})},token:d.edit_tokens?.chat_draft};
  return {value:d.notes||'',token:d.edit_tokens?.notes};
}
function reconcileDocumentDrafts(d){
  const fields=['notes','questions','chat',...arr(d.findings).map(f=>`finding:${f.id}`)];
  let changed=false;for(const field of fields){const snapshot=draftSnapshot(d,field);if(snapshot)changed=drafts.reconcile(d.id,field,snapshot.value,snapshot.token)||changed;}
  return changed;
}
function draftConflictAction(entry){return button(entry.error?.code==='edit_conflict'?'Сравнить версии':'Повторить',()=>entry.error?.code==='edit_conflict'?resolveDraftConflict(entry):drafts.flushEntry(entry).catch(e=>toast(e.message,{error:true})),'ghost small');}
function draftPreview(value){return typeof value==='string'?value:[value.question||'',value.selection?`Контекст: ${value.selection.text}`:''].filter(Boolean).join('\n\n');}
async function resolveDraftConflict(entry){
  if(entry.discarded||isDeletedDocument(entry.documentId))return;
  const body=node('div',{},node('p',{},'Загружаем сохранённую версию…'));
  modal('Изменения в другом окне','Ваш текст остаётся в этом окне до выбора версии.',body,[],{wide:true,documentId:entry.documentId});
  try{
    const d=await api(`/api/documents/${entry.documentId}`);if(entry.discarded||isDeletedDocument(entry.documentId)||isDeletedDocument(d.id)||!activeModal(body))return;
    const snapshot=draftSnapshot(d,entry.field);
    if(!snapshot||!snapshot.token){body.replaceChildren(notice('Это замечание изменилось или удалено. Скопируйте свой текст, затем откройте актуальный разбор.','warning'),node('pre',{class:'conflict-version'},draftPreview(entry.value)),button('Копировать мой текст',()=>copyText(draftPreview(entry.value)),'secondary','copy'));return;}
    const local=structuredClone(entry.value);
    body.replaceChildren(node('h3',{},'Мой текст'),node('pre',{class:'conflict-version'},draftPreview(local)||'Пусто'),node('h3',{},'Сохранено на сервере'),node('pre',{class:'conflict-version'},draftPreview(snapshot.value)||'Пусто'));
    const takeServer=button('Использовать сохранённую',()=>{if(entry.discarded||isDeletedDocument(entry.documentId))return;drafts.acceptServer(entry,snapshot.value,snapshot.token);if(state.current?.id===d.id){state.current=d;rememberDocumentTokens(d);reconcileDocumentDrafts(d);renderDocument();}if(activeModal(body))closeModal();},'secondary');
    const keepLocal=button('Сохранить мой текст',async()=>{if(entry.discarded||isDeletedDocument(entry.documentId))return;keepLocal.disabled=true;takeServer.disabled=true;entry.editToken=snapshot.token;entry.error=null;drafts.set(entry,local,{schedule:false});entry.dirty=true;try{await drafts.flushEntry(entry);if(entry.discarded||isDeletedDocument(entry.documentId))return;if(activeModal(body))closeModal();if(state.current?.id===d.id)renderInspector();toast('Ваш текст сохранён.');}catch(e){if(activeModal(body)){modalError(body,e);body.append(button('Обновить сравнение',()=>resolveDraftConflict(entry),'secondary','repeat'));}keepLocal.disabled=true;takeServer.disabled=false;}},'primary');
    body.append(node('div',{class:'micro-panel-actions'},takeServer,keepLocal));
  }catch(e){if(!entry.discarded&&!isDeletedDocument(entry.documentId)&&activeModal(body))body.replaceChildren(notice(e.message,'error'),button('Повторить',()=>resolveDraftConflict(entry),'secondary','repeat'));}
}
async function refreshAfterConflict(id,sequence){
  try{const d=await api(`/api/documents/${id}`);if(isDeletedDocument(d.id)||!sameDocumentView(id,sequence))return;state.current=d;rememberDocumentTokens(d);reconcileDocumentDrafts(d);renderDocument();}catch(e){if(sameDocumentView(id,sequence))toast(e.message,{error:true});}
}
const draftErrorNotices=new Map();
function refreshDraftStatus(entry){
  const prior=draftErrorNotices.get(entry.key);
  if(entry.discarded||!entry.dirty){prior?.item?.dismiss();draftErrorNotices.delete(entry.key);}
  else if(entry.state==='error'&&!prior){
    const label=entry.field==='notes'?'Заметка':entry.field==='questions'?'Вопросы':entry.field==='chat'?'Вопрос Qwen':'Заметка к замечанию';
    const item=toast(`Не удалось сохранить: ${label.toLocaleLowerCase()}. Текст остаётся в этом окне.`,{error:true,persistent:true,action:{label:entry.error?.code==='edit_conflict'?'Сравнить версии':'Повторить сохранение',run:async()=>{if(entry.error?.code==='edit_conflict'){await resolveDraftConflict(entry);return false;}try{await drafts.flushEntry(entry);return !entry.dirty;}catch{return false;}}}});
    draftErrorNotices.set(entry.key,{item});
  }
  for(const element of document.querySelectorAll('[data-draft-status]')){
    if(element.dataset.draftStatus!==entry.key)continue;
    const labels={pending:'Сохраняем…',saving:'Сохраняем…',saved:'Сохранено',error:'Не сохранено · повторите'};
    element.className=`draft-status ${entry.state}`;
    element.replaceChildren(icon(entry.state==='error'?'warning':entry.state==='saved'?'check':'history'),node('span',{},labels[entry.state]));
    if(entry.state==='error')element.append(draftConflictAction(entry));
  }
}
function draftStatus(entry){const status=node('div',{class:`draft-status ${entry.state}`,dataset:{draftStatus:entry.key},role:'status'});const labels={pending:'Сохраняем…',saving:'Сохраняем…',saved:'Сохранено',error:'Не сохранено · повторите'};status.append(icon(entry.state==='saved'?'check':entry.state==='error'?'warning':'history'),node('span',{},labels[entry.state]));if(entry.state==='error')status.append(draftConflictAction(entry));return status;}
function textDraft(field,document=state.current){
  const d=document,id=d.id,initial=field==='questions'?arr(d.questions).join('\n'):d.notes||'';
  const entry=drafts.ensure(id,field,initial,async value=>{
    const patch=field==='questions'?{questions:value.split('\n').map(q=>q.trim()).filter(Boolean)}:{notes:value};
    if(patch.questions&&(patch.questions.length>100||patch.questions.some(q=>q.length>2400)))throw new Error('Можно сохранить до 100 вопросов, каждый не длиннее 2400 символов.');
    const result=await reviewWrite(id,`/api/documents/${id}`,{method:'PATCH',body:{...patch,expected:{[field]:entry.editToken}}});
    entry.editToken=result.edit_tokens?.[field];
    if(state.current?.id===id){state.current[field]=result[field];state.current.brief=result.brief;state.current.edit_tokens={...state.current.edit_tokens,[field]:entry.editToken};}
  });
  if(entry.editToken===undefined)entry.editToken=d.edit_tokens?.[field];return entry;
}
function findingDraft(f){
  const id=state.current.id,entry=drafts.ensure(id,`finding:${f.id}`,f.note||'',async value=>{
    const result=await reviewWrite(id,`/api/documents/${id}/findings/${f.id}`,{method:'PATCH',body:{note:value,expected:{note:entry.editToken}}});
    entry.editToken=result.edit_tokens?.note;
    if(state.current?.id===id){const current=arr(state.current.findings).find(x=>x.id===f.id);if(current){current.note=result.note;current.edit_tokens={...current.edit_tokens,note:entry.editToken};}}
  });
  if(entry.editToken===undefined)entry.editToken=f.edit_tokens?.note;return entry;
}
function chatDraft(){
  const d=state.current,id=d.id,initial=draftSnapshot(d,'chat');
  const entry=drafts.ensure(id,'chat',initial.value,async value=>{
    const result=await reviewWrite(id,`/api/documents/${id}`,{method:'PATCH',body:{chat_draft:value,expected:{chat_draft:entry.editToken}}});
    entry.editToken=result.edit_tokens?.chat_draft;
    if(state.current?.id===id){state.current.chat_draft=result.chat_draft;state.current.edit_tokens={...state.current.edit_tokens,chat_draft:entry.editToken};}
  });
  if(entry.editToken===undefined)entry.editToken=initial.token;return entry;
}
function saveDraftNow(entry){return drafts.flushEntry(entry).catch(e=>{toast(e.message,{error:true});throw e;});}
async function flushBeforeAction(){
  const id=state.current?.id,sequence=state.selectSequence;if(!id)return false;
  try{
    do{
      await drafts.flush(id);if(!sameDocumentView(id,sequence))return false;
      await Promise.all([...pendingReviewWrites].filter(([,docId])=>docId===id).map(([promise])=>promise));
      if(!sameDocumentView(id,sequence))return false;
    }while(drafts.hasPendingSaves(id)||[...pendingReviewWrites.values()].includes(id));
    return true;
  }catch(e){toast(`Сначала сохраните изменения: ${e.message}`,{error:true});return false;}
}
function captureDrafts(){if(!state.current||isDeletedDocument(state.current.id)||hasPendingDocumentSelection())return;const sol=$('sol-chat-input');if(sol&&state.chatProvider==='sol'&&solDraft().question!==sol.value)saveSolDraft({...solDraft(),question:sol.value,caretStart:sol.selectionStart,caretEnd:sol.selectionEnd});const notes=$('document-notes'),questions=$('negotiation-questions'),input=$('chat-input');if(notes&&textDraft('notes').value!==notes.value)drafts.set(textDraft('notes'),notes.value);if(questions&&textDraft('questions').value!==questions.value)drafts.set(textDraft('questions'),questions.value);if(input&&!state.asking&&!qwenContextLocked()){const entry=chatDraft();if(entry.value.question!==input.value)editChatQuestion(entry,input.value);}}

function quickUpload(initialFiles=[]){
  if(!state.csrf){toast('Откройте приложение Пункт и проверьте соединение.',{error:true});return;}
  setSidebarOpen(false,{focus:false});
  if(state.uploading){toast('Файл уже загружается.');return;}
  if(initialFiles.length){uploadQuickFiles(initialFiles);return;}
  if(resumeNewUpload())return;
  $('quick-upload-input').click();
}
function resumeNewUpload(){return Boolean(pendingNewUpload?.resume());}
function hasUnsentUploadExpectations(){return Boolean(String(pendingNewUpload?.notes.value||'').trim());}
function retireNewUpload(collector){collector?.recoveryNotice?.remove();if(pendingNewUpload!==collector)return false;pendingNewUpload=null;return true;}
function beginUpload(){return {view:state.selectSequence,selection:state.selectionAttempt,upload:++latestUploadSequence};}
function ownsUploadView(owner,body=null){return owner.view===state.selectSequence&&owner.selection===state.selectionAttempt&&owner.upload===latestUploadSequence&&(body?activeModal(body):!$('modal').open);}
function uploadQuickFiles(files){
  if(!files.length||state.uploading)return;
  openUpload('new',files);
}

function uploadValidation(files,{existingCount=0}={}){
  const limits=state.health?.limits||{},max=limits.max_files||12;
  if(files.length+existingCount>max)return `В одном разборе может быть до ${max} файлов. Уберите лишние файлы или откройте их отдельным договором.`;
  for(const file of files){
    if(!file.size)return `Файл «${file.name}» пустой — в нём нет содержимого. Выберите сохранённую копию с текстом или изображением.`;
    if(!/\.(pdf|docx|png|jpe?g|tiff?|txt)$/i.test(file.name))return `Формат файла «${file.name}» не поддерживается. Сохраните его как PDF, DOCX или TXT; фотографии — как PNG, JPG или TIFF.`;
    if(file.size>(limits.max_file_mb||25)*1024*1024)return `Файл «${file.name}» больше ${limits.max_file_mb||25} МБ. Уменьшите размер файла или разделите документ на части.`;
  }
  const requestMb=limits.max_request_mb||80;
  if(files.reduce((sum,file)=>sum+file.size,0)>requestMb*1024*1024)return `Выбранные файлы превышают ${requestMb} МБ за одну загрузку. Уберите часть файлов и добавьте их к договору позже.`;
  return null;
}
function showUploadProblem(message,files,{retry=false}={}){
  const body=node('div',{},notice(message,'error'),node('ul',{class:'upload-recovery-files'},files.map(f=>node('li',{},f.name))));
  if(retry)body.append(node('p',{class:'modal-note'},'Файлы остаются выбранными в этом окне. При потере соединения проверьте список договоров перед повторной загрузкой.'));
  const choose=button('Выбрать другой файл',()=>{closeModal();quickUpload();},retry?'secondary':'primary','file');
  const actions=[button('Закрыть',closeModal,'secondary'),choose];
  if(retry)actions.push(button('Повторить',()=>{closeModal();uploadQuickFiles(files);},'primary','repeat'));
  modal('Не удалось открыть файл',retry?'Проверьте сообщение и выберите следующий шаг.':'Выберите другой файл или подготовьте новую копию.',body,actions);
}
function showCreatedRecovery(d,error){
  if(isDeletedDocument(d.id))return;
  const body=node('div',{},notice('Файл уже сохранён. Повторно загружать его не нужно.','warning'),node('p',{},error.message||'Не удалось обновить экран.'));
  modal('Открыть сохранённый договор','Загрузка завершилась, но отображение не обновилось.',body,[button('Закрыть',closeModal,'secondary'),button('Открыть договор',()=>{if(isDeletedDocument(d.id))return;closeModal();selectDocument(d.id,{document:d});},'primary','file')],{documentId:d.id});
}
async function refreshCreatedList(){
  try{await refreshDocuments();clearConnectionNotice('list');}
  catch{showConnectionNotice('Договор сохранён. Список документов пока не удалось обновить.',refreshCreatedList,'list');}
}
async function acceptCreatedDocument(d,{notes='',open=true,onNotesAccepted=null}={}){
  if(isDeletedDocument(d.id))return false;
  if(state.current?.id===d.id){captureDrafts();if(isDeletedDocument(d.id))return false;}
  const index=state.documents.findIndex(item=>item.id===d.id);
  if(index>=0)state.documents[index]=d;else state.documents.unshift(d);
  rememberDocumentTokens(d);
  const current=state.current?.id===d.id;
  if(current){state.current=d;reconcileDocumentDrafts(d);}
  let entry=null;
  if(notes.trim()){entry=textDraft('notes',d);drafts.set(entry,notes,{schedule:false});}
  if(current){
    renderDocument();schedulePoll();persistView();
  }else if(open)await selectDocument(d.id,{document:d});
  if(isDeletedDocument(d.id))return false;
  renderSidebar();
  if(entry){
    const visibleNotes=state.current?.id===d.id?$('document-notes'):null;
    if(!entry.discarded&&entry.value===notes&&(!visibleNotes||visibleNotes.value===notes))onNotesAccepted?.();
    try{await drafts.flushEntry(entry);}
    catch{if(open&&state.current?.id===d.id){setTab('notes');toast('Файл сохранён. Заметка осталась в этом окне: нажмите «Повторить» рядом с ней.',{error:true});}}
  }
  if(isDeletedDocument(d.id))return false;
  if(!open){
    toast(entry?.dirty?'Файл загружен. Ваша заметка ждёт повторного сохранения.':`Загрузка завершена: ${d.title||'договор'}.`,{error:Boolean(entry?.dirty),persistent:true,action:{label:'Открыть загруженный договор',run:async()=>{
      if(isDeletedDocument(d.id))return false;
      await selectDocument(d.id);
      if(state.current?.id!==d.id)return false;
      if(entry?.dirty)openQuestionOrNotes(entry);
    }}});
  }
  await refreshCreatedList();
  return !isDeletedDocument(d.id);
}
function openQuestionOrNotes(entry){if(entry.discarded||isDeletedDocument(entry.documentId))return;setTab('notes');requestAnimationFrame(()=>{if(state.current?.id===entry.documentId){$('document-notes')?.focus();$('document-notes')?.scrollIntoView({block:'center'});}});}

function showConnectionNotice(message,retry,kind='document'){
  const region=$('connection-region');if(!region)return;
  const owner=JSON.stringify([state.current?.id,state.current?.run_id,kind]);
  if(region.dataset.owner!==owner||!region._notice){
    region._notice=node('span',{role:'status'},message);region._retry=button('Повторить соединение',()=>region._retryAction?.(),'secondary small','repeat');
    region.replaceChildren(region._notice,region._retry);region.dataset.owner=owner;
  }else if(region._notice.textContent!==message)region._notice.textContent=message;
  region._retryAction=()=>{if(JSON.stringify([state.current?.id,state.current?.run_id,kind])===owner)return retry();};
  region.dataset.kind=kind;region.hidden=false;
}
function clearConnectionNotice(kind){
  const region=$('connection-region');if(!region||kind&&region.dataset.kind!==kind)return;
  const owned=region.contains(document.activeElement);region.hidden=true;region._retryAction=null;
  if(owned)workspaceFocusTarget()?.focus({preventScroll:true});
}

function renderReadablePage(file,page){
  const label=bundleFileLabel(file.id,file.name)||'Файл';
  const paper=node('div',{class:'document-readable',dataset:{fileId:file.id,page},'aria-label':`Текст ${label}, страница ${page}`});
  paper.append(node('div',{class:'reading-page-label'},`${label} · страница ${page}`));
  const spans=arr(state.current.spans).filter(s=>s.file_id===file.id&&Number(s.page)===Number(page));
  for(const s of spans){
    const text=node('p',{class:'reading-text',dataset:{sourceId:s.id}},s.text);
    const open=node('button',{type:'button',class:'reading-source-button','aria-label':`Спросить о фрагменте: ${sourceLabel(s)}`,title:'Спросить о фрагменте',onclick:()=>useSourceContext([s.id],s.text)},icon('message'));soonIf(open,{badge:false});
    paper.append(node('div',{class:`reading-block ${state.sourceIds.includes(s.id)?'selected':''}`,dataset:{sourceId:s.id}},text,node('div',{class:'reading-actions'},open,soonIf(button('Уточнить текст',()=>openOcr(s),'ghost small','edit')))));
  }
  if(!spans.length)paper.append(notice('Текст этой страницы пока не извлечён. Откройте оригинал.','warning'));
  return paper;
}
function setViewerMode(mode){state.viewerMode=mode;state.selection=null;state.renderKey='';$('selection-tools').hidden=true;renderViewer();persistView();}
function refreshViewerMode(){for(const mode of ['text','original']){$(`viewer-mode-${mode}`).setAttribute('aria-pressed',String(state.viewerMode===mode));$(`viewer-mode-${mode}`).classList.toggle('active',state.viewerMode===mode);}$('viewer-mode-hint').textContent=state.viewerMode==='text'?(isV2()?'Вопрос по фразе: скоро':'Выделите фразу и задайте вопрос'):'Нажмите на пункт, чтобы открыть его текст';}
function captureSelection(){
  const selection=window.getSelection(),tools=$('selection-tools');
  if(!tools||!state.current)return;
  if(!selection||selection.isCollapsed||!selection.rangeCount){tools.hidden=true;return;}
  const range=selection.getRangeAt(0),ancestor=range.commonAncestorContainer.nodeType===1?range.commonAncestorContainer:range.commonAncestorContainer.parentElement;
  const region=ancestor?.closest('.document-readable, #selected-source-text');
  if(!region){tools.hidden=true;return;}
  const text=selection.toString().trim();
  const elements=region.id==='selected-source-text'?[region]:[...region.querySelectorAll('.reading-text')];
  const ids=elements.filter(el=>range.intersectsNode(el)).map(el=>el.dataset.sourceId).filter(Boolean);
  if(!text||!ids.length){tools.hidden=true;return;}
  const valid=text.length<=6000&&ids.length<=8;
  state.selection={document_id:state.current.id,source_revision:state.current.source_revision,source_ids:ids,text};
  tools.hidden=false;$('selection-caption').textContent=valid?`${text.length} ${plural(text.length,['символ','символа','символов'])} · ${ids.length===1?sourceLabel(source(ids[0])):ids.length+' фрагментов'}`:'Выделите до 6000 символов и 8 фрагментов';$('ask-selection').disabled=!valid||isV2();
}
let qwenContextSwitch=null;
function qwenContextLocked(){return Boolean(qwenContextSwitch&&qwenContextSwitch.documentId===state.current?.id);}
function qwenContextKey(value,d=state.current){return `punkt.qwen-inactive.v1:${d.id}:${JSON.stringify([value.source_revision,value.selection?.source_ids||[],value.selection?.text||''])}`;}
async function switchQwenContext(target,defaultQuestion=''){
  const d=state.current;if(!d||isDeletedDocument(d.id))return false;if(qwenContextSwitch||state.asking){toast('Дождитесь завершения текущего действия Qwen.');return false;}
  captureDrafts();const entry=chatDraft(),before=structuredClone(entry.value),revision=entry.revision,sourceRevision=d.source_revision,sequence=state.selectSequence,viewIntent=navigationState.scrollIntent,originTab=state.tab,originProvider=state.chatProvider;
  const same=qwenContextKey(before,d)===qwenContextKey(target,d);
  const controls=[...document.querySelectorAll('#chat-input, #chat-provider, .suggested-questions button, .chat-source-context button, #task-tabs button')].map(element=>({element,disabled:element.disabled}));
  qwenContextSwitch=entry;for(const {element} of controls)element.disabled=true;
  try{
    if(!same){
      await drafts.flushEntry(entry);
      if(isDeletedDocument(d.id)||!sameDocumentView(d.id,sequence)||state.current.source_revision!==sourceRevision)return false;
      if(entry.revision!==revision)throw new Error('Вопрос изменился во время перехода. Повторите действие.');
      if(isDeletedDocument(d.id))return false;
      localStorage.setItem(qwenContextKey(before,d),JSON.stringify(before));
      const archived=JSON.parse(localStorage.getItem(qwenContextKey(target,d))||'null');
      const compatible=archived&&typeof archived.question==='string'&&qwenContextKey(archived,d)===qwenContextKey(target,d);
      const candidate={...target,question:compatible?archived.question:defaultQuestion,...(compatible&&archived.client_request_id?{client_request_id:archived.client_request_id}:{})};
      drafts.set(entry,candidate,{schedule:false});
      try{await drafts.flushEntry(entry);}catch(error){drafts.set(entry,before,{schedule:false});throw error;}
      try{localStorage.removeItem(qwenContextKey(target,d));}catch{/* The server is authoritative after its successful save. */}
    }
    if(!sameDocumentView(d.id,sequence))return false;
    if(navigationState.scrollIntent!==viewIntent||state.tab!==originTab||state.chatProvider!==originProvider)return true;
    state.chatProvider='qwen';state.selection=null;$('selection-tools').hidden=true;qwenContextSwitch=null;setTab('chat',{capture:false});
    focusComposer('qwen');announce(target.selection?'Qwen выбран. Выделенный текст добавлен к вопросу.':'Qwen выбран. Контекст: весь договор.');return true;
  }catch(error){toast(`Контекст не изменён. ${error.message} Черновик остаётся доступным.`,{error:true,persistent:true});return false;}
  finally{const failed=Boolean(qwenContextSwitch);qwenContextSwitch=null;for(const {element,disabled} of controls)element.disabled=disabled;if(failed&&sameDocumentView(d.id,sequence))renderTabs();if(failed&&sameDocumentView(d.id,sequence)&&state.tab==='chat'&&state.chatProvider===originProvider)renderInspector();}
}
function useSourceContext(ids,text){
  if(isV2()){toast(SOON_TEXT);return Promise.resolve(false);}
  const d=state.current,valid=arr(ids).map(source).filter(Boolean);if(!d||!valid.length)return Promise.resolve(false);
  if(text.length>6000){toast('Выделите нужную фразу: до 6000 символов.',{error:true});return Promise.resolve(false);}
  return switchQwenContext({selection:{source_ids:valid.map(s=>s.id),text},source_revision:d.source_revision},'Что означает этот фрагмент?');
}
function clearQwenContext(){return switchQwenContext({selection:null,source_revision:state.current.source_revision});}
function askSelection(){const selected=state.selection;if(!selected||selected.document_id!==state.current?.id||selected.source_revision!==state.current.source_revision){toast('Выделите фразу заново.',{error:true});return;}useSourceContext(selected.source_ids,selected.text);}
function sourceContextCard(entry){
  const context=entry.value.selection;if(!context)return null;
  const first=source(context.source_ids[0]),stale=entry.value.source_revision!==state.current.source_revision||!first;
  const card=node('div',{class:`chat-source-context ${stale?'stale':''}`},node('div',{class:'chat-source-heading'},icon('quote'),node('strong',{},stale?'Источник изменился':`Вопрос по ${sourceLabel(first)}`),Object.assign(button('Общий вопрос по договору',clearQwenContext,'ghost small','close'),{disabled:qwenContextLocked()})),node('blockquote',{},context.text));
  card.append(node('p',{class:'hint'},'Активный черновик сохраняется на сервере. Черновик другого контекста хранится в этом браузере.'));
  if(stale)card.append(node('p',{},'Выделите фразу заново или уберите контекст, чтобы задать общий вопрос.'));
  else card.append(button('Показать в документе',()=>openSources(context.source_ids),'ghost small','eye'));
  return card;
}

function appendRiskMicroactions(card,f){
  const help=f.help||{},example=node('div',{class:'risk-micro-panel',id:`example-${f.id}`,hidden:true});
  example.append(node('div',{class:'micro-panel-title'},icon('info'),help.example_title||'Условный пример'),node('p',{},help.example||'Уточните, как это условие будет действовать в вашей ситуации.'),help.caveat?node('small',{},help.caveat):null);
  const questionPanel=node('div',{class:'risk-micro-panel',id:`question-${f.id}`,hidden:true});
  const entry=drafts.ensure(state.current.id,`question-help:${f.id}`,help.question||`Просьба уточнить условие «${f.title}».`);
  const question=node('textarea',{value:entry.value,class:'risk-question-input','aria-label':`Вопрос для обсуждения: ${f.title}`,maxLength:2400,oninput:e=>drafts.set(entry,e.target.value,{schedule:false})});
  const add=button('В мой список вопросов',async()=>{add.disabled=true;const snapshot=question.value;try{const saved=await addPreparedQuestion(snapshot,f);if(saved){entry.saved=JSON.stringify(snapshot);entry.dirty=JSON.stringify(entry.value)!==entry.saved;}}catch{/* Error and retained draft are shown by addPreparedQuestion. */}finally{add.disabled=false;}},'primary small','plus');
  questionPanel.append(node('label',{},'Готовый вопрос · можно отредактировать'),question,node('div',{class:'micro-panel-actions'},add,button('Копировать',()=>copyText(question.value),'ghost small','copy')),button('Открыть мой список вопросов',openQuestionList,'ghost small','arrow-right'));
  function toggle(panel,trigger){panel.hidden=!panel.hidden;trigger.setAttribute('aria-expanded',String(!panel.hidden));if(!panel.hidden&&panel===questionPanel)question.focus();}
  const explain=button('Объяснить на примере',()=>toggle(example,explain),'secondary small','info');explain.setAttribute('aria-expanded','false');explain.setAttribute('aria-controls',example.id);
  const prepare=button('Подготовить вопрос',()=>toggle(questionPanel,prepare),'secondary small','message');prepare.setAttribute('aria-expanded','false');prepare.setAttribute('aria-controls',questionPanel.id);
  card.append(node('div',{class:'risk-micro-actions'},explain,prepare),example,questionPanel);
}
async function addPreparedQuestion(question,f){
  question=question.trim();if(!question){toast('Введите вопрос.',{error:true});return false;}
  const entry=textDraft('questions');const values=entry.value.split('\n').map(s=>s.trim()).filter(Boolean);
  if(values.includes(question)){try{await drafts.flushEntry(entry);toast('Этот вопрос уже в вашем списке.');return true;}catch(e){toast(e.message,{error:true});throw e;}}
  values.push(question);drafts.set(entry,values.join('\n'));
  try{await drafts.flushEntry(entry);toast('Вопрос сохранён. Он появится в личном итоге и заметках.');return true;}catch(e){toast(e.message,{error:true});throw e;}
}

function compactSummaryField(f){
  const ids=arr(f.source_ids).filter(id=>source(id));const uncertain=['missing','unreadable','unsupported','unclear'].includes(f.status);
  const value=display(f.value)||FIELD_STATUS[f.status]||'Нет значения',primary=f.status==='found'&&display(f.value).trim()&&(f.key==='salary'||f.key==='price');
  const card=node('button',{type:'button',class:`field-card compact-field ${uncertain?'missing':''} ${display(f.value).length>64?'prose-field':''} ${primary?'primary-field':''}`,dataset:{fieldKey:f.key},disabled:!ids.length,title:f.excerpt||f.value||'',onclick:()=>openSources(ids)},node('span',{class:'field-label'},f.label||f.key),node('span',{class:'field-value'},value));
  if(f.detail)card.append(node('span',{class:'field-detail'},f.detail));
  const location=ids.length?sourceLabel(source(ids[0])):FIELD_STATUS[f.status]||'Без источника';
  if(ids.length||location!==value)card.append(node('span',{class:'field-source'},ids.length?icon('quote'):icon('info'),location));return card;
}
function briefDownload(format='html'){return (async()=>{captureDrafts();if(!await flushBeforeAction())return;const d=state.current;if(!d||PROCESSING.has(d.status))return;const link=node('a',{href:`/api/documents/${d.id}/export?view=brief&format=${format}`,download:`punkt-personal-summary-v${d.version}.${format}`});document.body.append(link);link.click();link.remove();announce('Личный итог подготовлен для скачивания.');})();}
async function openPersonalBrief(){
  const id=state.current?.id;if(!id||PROCESSING.has(state.current.status))return;
  captureDrafts();if(!await flushBeforeAction())return;
  const body=node('div',{class:'personal-brief'},node('p',{},'Собираем сохранённые условия и решения…'));
  modal('Мой итог','Личный итог: ваши записи и решения по базовым замечаниям.',body,[],{wide:true,documentId:id});
  try{
    const d=await api(`/api/documents/${id}`);if(isDeletedDocument(id)||isDeletedDocument(d.id)||state.current?.id!==id||!$('modal').open||!body.isConnected)return;
    const b=d.brief||{};state.current.brief=b;body.replaceChildren(node('h3',{},d.title),node('p',{class:'brief-meta'},`Версия ${d.version} · ${PROFILES[d.profile]||'Договор'} · ${PARTIES[d.party]||'Обе стороны'}`));
    body.append(node('p',{class:'brief-scope'},`Отдельные отчёты: Sol — ${d.sol_report?'сохранён':'не сохранён'}; ТК РФ — ${d.clause_audit||Object.values(d.clause_audit_variants||{}).some(Boolean)?'сохранён':'не сохранён'}. Их выводы и решения не входят в личный итог. Наличие отчёта не подтверждает его свежесть или полноту проверки.`));const fields=node('dl',{class:'brief-fields'});for(const f of arr(b.highlights))fields.append(node('dt',{},f.label),node('dd',{},f.value,f.detail?node('small',{},f.detail):null));body.append(fields);
    body.append(node('h3',{},'Базовые замечания и решения'));
    for(const f of arr(d.findings))body.append(node('div',{class:'brief-finding'},node('strong',{},f.title),badge(FINDING_STATUS[f.status||'open']),f.note?node('p',{},f.note):null));
    if(!arr(d.findings).length)body.append(node('p',{},'Выполненные базовые проверки не выявили замечаний. Это не подтверждает безопасность договора.'));
    if(d.notes)body.append(node('h3',{},'Мои заметки'),node('p',{class:'brief-notes'},d.notes));
    if(arr(d.questions).length)body.append(node('h3',{},'Что уточнить'),node('ul',{},d.questions.map(q=>node('li',{},q))));
    if(arr(b.limits).length)body.append(node('details',{class:'details-block'},node('summary',{},'Границы проверки'),node('ul',{class:'details-content'},b.limits.map(v=>node('li',{},display(v))))));
    body.append(node('p',{class:'modal-note'},'Личный итог включает ваши заметки. Перед передачей другому человеку проверьте его содержимое.'));
    const copy=button('Копировать итог',async()=>{if(isDeletedDocument(id))return;copy.disabled=true;try{const response=await fetch(`/api/documents/${id}/export?view=brief&format=txt`,{credentials:'same-origin',redirect:'error'});if(!response.ok)throw new Error('Не удалось подготовить текст итога.');const text=await response.text();if(isDeletedDocument(id))return;await copyText(text);}catch(e){toast(e.message,{error:true});}finally{copy.disabled=false;}},'secondary','copy');
    const download=(format)=>node('a',{class:`button ${format==='html'?'primary':'secondary'}`,href:`/api/documents/${id}/export?view=brief&format=${format}`,download:`punkt-personal-summary-v${d.version}.${format}`},icon('download'),`Скачать ${format.toUpperCase()}`);
    const footer=node('div',{class:'modal-footer'},copy,download('docx'),download('html'));
    $('modal-content').append(footer);
  }catch(e){if(isDeletedDocument(id)||!activeModal(body))return;body.replaceChildren(notice(e.message,'error'),button('Повторить',openPersonalBrief,'secondary','repeat'));}
}

function setupReportDisclosures(p){
  const reading=state.reportViews?.[p.dataset.reportReadingIdentity];if(!reading)return;
  const disclosures=[...p.querySelectorAll('details.details-block')];
  disclosures.forEach((detail,index)=>{const key=String(index);detail.dataset.disclosureKey=key;if(Array.isArray(reading.disclosures))detail.open=reading.disclosures.includes(key);detail.addEventListener('toggle',()=>{reading.disclosures=disclosures.filter(d=>d.open).map(d=>d.dataset.disclosureKey);persistView();});});
}
function reportScrollOwner(){const p=$('inspector');return scrollOwner(p)?p:$('workspace');}
function captureReportReading(){
  const p=$('inspector'),identity=p?.dataset.reportReadingIdentity,reading=identity&&state.reportViews?.[identity];if(!reading)return;
  reading.innerTop=$('inspector').scrollTop||0;reading.outerTop=$('workspace').scrollTop||0;
  const owner=reportScrollOwner();if(!owner?.getBoundingClientRect)return;
  const top=owner.getBoundingClientRect().top,selector=p.dataset.reportReadingKind==='audit'?'[data-audit-item]':'[data-sol-finding-id]';
  const cards=[...p.querySelectorAll(selector)],card=cards.find(c=>c.getBoundingClientRect().bottom>top);
  if(card){reading.anchor=card.dataset.auditItem||card.dataset.solFindingId;reading.offset=Math.max(-10000,Math.min(10000,card.getBoundingClientRect().top-top));}
}
function restoreReportReading(){
  const p=$('inspector'),identity=p?.dataset.reportReadingIdentity,reading=identity&&state.reportViews?.[identity];if(!reading)return;
  scrollToPosition(p,Number.isFinite(reading.innerTop)?reading.innerTop:0);scrollToPosition($('workspace'),Number.isFinite(reading.outerTop)?reading.outerTop:0);
  if(!reading.anchor)return;
  const owner=reportScrollOwner();if(!owner?.getBoundingClientRect)return;
  const attribute=p.dataset.reportReadingKind==='audit'?'data-audit-item':'data-sol-finding-id',card=p.querySelector(`[${attribute}="${CSS.escape(reading.anchor)}"]`);
  if(card)scrollToPosition(owner,owner.scrollTop+card.getBoundingClientRect().top-owner.getBoundingClientRect().top-(Number.isFinite(reading.offset)?reading.offset:0));
}

function protectDraftUnload(e){captureDrafts();if(drafts.hasUnsaved()||hasUnsavedSolDrafts()||hasUnsentUploadExpectations()){e.preventDefault();e.returnValue='';}}

function bindUxEvents(){
  $('workspace')?.addEventListener('scroll',()=>{captureReportReading();captureWorkspaceScroll();persistView();});
  $('inspector')?.addEventListener('scroll',()=>{if(!state.current)return;captureReportReading();state.readingPositions=state.readingPositions||{};state.readingPositions[state.tab]=$('inspector').scrollTop;persistView();});
  $('close-source-peek')?.addEventListener('click',()=>showWorkspacePane('analysis',{focus:true}));
  document.addEventListener('keydown',e=>{if($('modal')?.open||navigationState.pane!=='document')return;if(e.key==='Escape'){e.preventDefault();showWorkspacePane('analysis',{focus:true});}if(e.key==='Tab'&&isCompactLayout()){const controls=[...$('document-pane').querySelectorAll('button,select,input,a[href],textarea,[tabindex]')].filter(canFocus);if(!controls.length)return;const first=controls[0],last=controls.at(-1);if(e.shiftKey&&(document.activeElement===first||!controls.includes(document.activeElement))){e.preventDefault();last.focus();}else if(!e.shiftKey&&(document.activeElement===last||!controls.includes(document.activeElement))){e.preventDefault();first.focus();}}});

  bindSimpleNavigation();
  $('quick-upload-input').addEventListener('change',e=>{const files=[...e.target.files];e.target.value='';uploadQuickFiles(files);});
  $('personal-summary').addEventListener('click',openPersonalBrief);
  $('viewer-mode-text').addEventListener('click',()=>setViewerMode('text'));
  $('viewer-mode-original').addEventListener('click',()=>setViewerMode('original'));
  $('ask-selection').addEventListener('mousedown',e=>e.preventDefault());$('ask-selection').addEventListener('click',askSelection);
  document.addEventListener('selectionchange',captureSelection);
  window.addEventListener('beforeunload',protectDraftUnload);
  document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='hidden'){captureDrafts();drafts.flush().catch(()=>{});}});
}


function showChatResult(answerId,{pending=false,error=false,ifStillActive=false}={}){
  const id=state.current?.id,expectedFocus=document.activeElement;
  requestAnimationFrame(()=>{
    if(state.current?.id!==id||state.tab!=='chat'||(isCompactLayout()&&navigationState.pane!=='analysis')||(ifStillActive&&document.activeElement!==expectedFocus))return;
    const target=pending?$('chat-pending'):error?$('chat-input'):$('inspector')?.querySelector(`[data-answer-id="${CSS.escape(answerId)}"]`);
    if(!canFocus(target))return;
    target.focus({preventScroll:true});target.scrollIntoView({block:'start',behavior:'instant'});
  });
}

function ensureMobileFocusVisible(target){
  if(!isCompactLayout()||!target||!$('main')?.contains(target)||$('modal')?.open)return;
  requestAnimationFrame(()=>{
    if(document.activeElement!==target||!isCompactLayout()||$('modal')?.open||!canFocus(target))return;
    let top=document.querySelector('.mobile-bar')?.getBoundingClientRect().bottom||0;
    const toggle=$('workspace-switch'),tabs=$('analysis-tabs');
    if(target.closest('.workspace-grid')){
      if(toggle&&!toggle.hidden&&$('main').contains(toggle))top=Math.max(top,toggle.getBoundingClientRect().bottom);
      if(target.closest('#inspector')&&tabs&&$('main').contains(tabs)&&!tabs.closest('[hidden]'))top=Math.max(top,tabs.getBoundingClientRect().bottom);
    }
    const rect=target.getBoundingClientRect();
    if(rect.top<top&&top<window.innerHeight)window.scrollBy({top:rect.top-top-8,behavior:'instant'});
  });
}
