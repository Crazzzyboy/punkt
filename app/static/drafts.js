/* Drafts are held in memory and saved only to this application's local server. */
'use strict';
class PunktDrafts {
  constructor({delay=650, onChange=()=>{}, isDeleted=()=>false}={}) { this.isDeleted=isDeleted; this.delay=delay; this.onChange=onChange; this.entries=new Map(); this.discardedDocuments=new Set(); }
  key(documentId, field) { return `${documentId}:${field}`; }
  ensure(documentId, field, value, save=null) {
    if(this.isDeleted(documentId)||this.discardedDocuments.has(documentId))throw new Error('Документ удалён.');
    const key=this.key(documentId,field);
    let entry=this.entries.get(key);
    if(!entry){entry={key,documentId,field,value:structuredClone(value),saved:JSON.stringify(value),revision:0,dirty:false,state:'saved',error:null,timer:null,pending:null,save};this.entries.set(key,entry);}
    else if(save)entry.save=save;
    return entry;
  }
  reconcile(documentId, field, value, token) {
    if(this.isDeleted(documentId)){this.discard(documentId);return false;}
    const entry=this.entries.get(this.key(documentId,field));
    if(!entry||entry.dirty||entry.pending)return false;
    if(token!==undefined)entry.editToken=token;
    const serial=JSON.stringify(value);
    if(serial===entry.saved)return false;
    entry.value=structuredClone(value);entry.saved=serial;entry.revision++;
    entry.state='saved';entry.error=null;this.onChange(entry);return true;
  }
  acceptServer(entry,value,token){
    if(this.isDeleted(entry.documentId)){this.discard(entry.documentId);return;}
    if(entry.discarded)return;
    clearTimeout(entry.timer);entry.timer=null;entry.value=structuredClone(value);
    entry.saved=JSON.stringify(value);entry.editToken=token;entry.revision++;
    entry.dirty=false;entry.state='saved';entry.error=null;this.onChange(entry);
  }
  set(entry,value,{schedule=true}={}) {
    if(this.isDeleted(entry.documentId)){this.discard(entry.documentId);return;}
    if(entry.discarded)return;
    const conflict=entry.error?.code==='edit_conflict'?entry.error:null;
    entry.value=structuredClone(value);entry.revision++;
    entry.dirty=Boolean(conflict)||JSON.stringify(value)!==entry.saved;
    entry.error=conflict;entry.state=entry.pending?'saving':conflict?'error':entry.dirty?'pending':'saved';
    clearTimeout(entry.timer);entry.timer=null;
    this.onChange(entry);
    if(entry.dirty&&entry.save&&schedule&&!conflict)entry.timer=setTimeout(()=>this.flushEntry(entry).catch(()=>{}),this.delay);
  }
  async flushEntry(entry) {
    clearTimeout(entry.timer);entry.timer=null;
    if(this.isDeleted(entry.documentId)){this.discard(entry.documentId);return;}
    if(entry.discarded)return;
    if(entry.pending){await entry.pending;if(entry.dirty)return this.flushEntry(entry);return;}
    if(!entry.dirty||!entry.save)return;
    const snapshot=structuredClone(entry.value), serial=JSON.stringify(snapshot);
    entry.state='saving';this.onChange(entry);
    entry.pending=(async()=>{
      try {await Promise.resolve().then(()=>{if(this.isDeleted(entry.documentId)){this.discard(entry.documentId);return;}return entry.discarded?undefined:entry.save(snapshot);});if(this.isDeleted(entry.documentId)){this.discard(entry.documentId);return;}if(entry.discarded)return;entry.saved=serial;entry.dirty=JSON.stringify(entry.value)!==serial;entry.state=entry.dirty?'pending':'saved';entry.error=null;}
      catch(error){if(this.isDeleted(entry.documentId)){this.discard(entry.documentId);return;}if(entry.discarded)return;entry.dirty=true;entry.state='error';entry.error=error;throw error;}
      finally {entry.pending=null;if(!entry.discarded)this.onChange(entry);}
    })();
    await entry.pending;
    if(entry.dirty)return this.flushEntry(entry);
  }
  async flush(documentId=null) {
    do {
      const results=await Promise.allSettled([...this.entries.values()].filter(e=>(!documentId||e.documentId===documentId)&&e.save).map(e=>this.flushEntry(e)));
      const failure=results.find(r=>r.status==='rejected');if(failure)throw failure.reason;
    } while(this.hasPendingSaves(documentId));
  }
  hasPendingSaves(documentId=null){return [...this.entries.values()].some(e=>(!documentId||e.documentId===documentId)&&e.save&&(e.dirty||e.pending));}
  hasUnsaved(documentId=null){return [...this.entries.values()].some(e=>(!documentId||e.documentId===documentId)&&(e.dirty||e.pending));}
  discard(documentId){this.discardedDocuments.add(documentId);for(const [key,e] of this.entries){if(e.documentId===documentId){clearTimeout(e.timer);e.discarded=true;e.dirty=false;this.entries.delete(key);this.onChange(e);}}}
}
if(typeof module!=='undefined'&&module.exports)module.exports={PunktDrafts};
