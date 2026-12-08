'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const esc=s=>String(s??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const api=async(path,opt={})=>{let r;try{r=await fetch('/api/v2'+path,opt)}catch(e){throw Error('Server non raggiungibile. Apri Maleduclasse Audio Flow.')}if(!r.ok){let err=await r.json().catch(()=>({detail:r.statusText}));throw Error(typeof err.detail==='string'?err.detail:JSON.stringify(err.detail))}return r.headers.get('content-type')?.includes('application/json')?r.json():r};
const send=(path,body,method='POST')=>api(path,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
const notify=(msg,error=false)=>{const t=$('#toast');t.textContent=msg;t.style.background=error?'#5b2e36':'#263e35';t.hidden=false;clearTimeout(notify.timer);notify.timer=setTimeout(()=>t.hidden=true,4400)};
const guard=async(fn)=>{try{await fn()}catch(e){console.error(e);notify(e.message||String(e),true)}};
var mafSyncStamp=null,mafSyncPollBusy=false;
let state={pid:null,data:null,cast:{actors:[],characters:[]},dirty:false,view:'script',selectedLine:null,selected:new Set(),activeTrack:null,zoom:70,playhead:0,playing:false,playTimers:[],playAudios:[],playFrame:null,soundFilter:'',history:[],future:[],frameRate:25,mentionIndex:0};
const defColor={voice:'#35a971',temp:'#926246',sfx:'#d6659b',music:'#d3b33b',ambient:'#d8873d'};
function modal(title,html){return new Promise(resolve=>{const m=$('#modal');$('#modalTitle').textContent=title;$('#modalBody').innerHTML=html;m.hidden=false;const end=v=>{m.hidden=true;$('#modalCancel').onclick=null;$('#modalConfirm').onclick=null;resolve(v)};$('#modalCancel').onclick=()=>end(false);$('#modalConfirm').onclick=()=>end(true)})}
const timeFmt=s=>{s=Math.max(0,s);const m=Math.floor(s/60),ss=Math.floor(s%60),ms=Math.floor((s%1)*1000);return `${String(m).padStart(2,'0')}:${String(ss).padStart(2,'0')}.${String(ms).padStart(3,'0')}`};
const clamp=(x,a,b)=>Math.min(b,Math.max(a,x));
async function projects(){const ps=await api('/projects');$('#projectList').innerHTML=ps.map(p=>`<div class="project-entry"><button class="project-item ${p.id===state.pid?'active':''}" data-pid="${p.id}">${esc(p.title)}<small>Revisione ${p.revision}</small></button><button class="project-options" data-project-menu="${p.id}" title="Opzioni progetto">⋯</button></div>`).join('');$$('[data-pid]').forEach(el=>el.onclick=()=>guard(()=>openProject(el.dataset.pid)));$$('[data-project-menu]').forEach(el=>el.onclick=e=>{e.stopPropagation();const p=ps.find(x=>x.id===el.dataset.projectMenu);openContext(e,[{label:'Rinomina progetto',fn:async()=>{const name=prompt('Nome progetto:',p.title);if(!name?.trim()||name===p.title)return;await send(`/projects/${p.id}`,{title:name.trim()},'PATCH');if(state.pid===p.id)$('#projectTitle').textContent=name.trim();await projects()}},{label:'Elimina definitivamente progetto',fn:async()=>{if(!await modal('Eliminazione definitiva',`<p>Questa operazione cancellerà <b>${esc(p.title)}</b>, tutte le battute e i file locali del progetto. Il cast globale e la libreria audio non vengono modificati.</p><p>Non è possibile annullare. Conserva prima una copia esterna del tuo archivio progetti se vuoi recuperarlo.</p>`))return;await api(`/projects/${p.id}/permanent`,{method:'DELETE'});if(state.pid===p.id){stopPlayback();state.pid=null;state.data=null;$('#workspace').hidden=true;$('#welcome').hidden=false}await projects();notify('Progetto eliminato definitivamente')}},{label:'Archivia progetto (backup recuperabile)',fn:async()=>{if(!await modal('Archiviare il progetto?',`<p><b>${esc(p.title)}</b> sarà rimosso dalla lista, ma file e dati saranno conservati nell'archivio di Maleduclasse.</p>`))return;await api(`/projects/${p.id}`,{method:'DELETE'});if(state.pid===p.id){stopPlayback();state.pid=null;state.data=null;$('#workspace').hidden=true;$('#welcome').hidden=false}await projects();notify('Progetto archiviato: media e backup conservati') } }])})}
async function openProject(pid){if(state.dirty&&!await modal('Modifiche non salvate','<p>Hai modificato la sceneggiatura senza salvare. Aprire un altro progetto scarterà la bozza.</p>'))return;stopPlayback();mafSyncStamp=null;state.pid=pid;state.selectedLine=null;state.selected=new Set();state.dirty=false;state.history=[];state.future=[];$('#workspace').hidden=false;$('#welcome').hidden=true;await refresh();await projects();setView('script')}
async function refresh(){if(!state.pid)return;state.data=await api(`/projects/${state.pid}`);state.cast=state.data.cast;$('#projectTitle').textContent=state.data.project.title;$('#projectSubtitle').textContent=`EPISODIO · REVISIONE ${state.data.project.revision}`;$('#scriptText').value=state.data.project.script;recomputeMentionRank();paintScript();updateScriptSearch();state.dirty=false;dirtyUI();renderAll()}
function renderAll(){renderCast();renderCharacterRail();renderStats();renderIssues();renderRecording();renderSounds();renderTimeline()}
function setView(v){state.view=v;document.body.dataset.section=v;$$('.tabs button').forEach(b=>b.classList.toggle('active',b.dataset.view===v));$$('.view').forEach(el=>el.hidden=el.id!==`view-${v}`);if(v==='timeline')renderTimeline();if(v==='record')renderRecording();if(v==='sounds')renderSounds()}
function dirtyUI(){$('#dirtyLabel').textContent=state.dirty?'● Modifiche non salvate':'✓ Salvato';$('#dirtyLabel').style.color=state.dirty?'#efc474':'#83cfa9'}
function charNames(){return state.cast.characters||[]}
function normalizeTag(s){return s.trim().normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase()}
function resolveCharacter(token) {
  const key = token.trim().replace(/:+$/, '').toLowerCase();
  const chars = charNames();
  const exact = chars.find(c => c.name.toLowerCase() === key);
  if (exact) return exact;
  const matches = chars.flatMap(c => c.name.toLowerCase().split(/\s+/).filter(word => word === key).map(() => c));
  return matches.length === 1 ? matches[0] : null;
}
const mentionRank=new Map();
let mentionDismissedAt=null;
function recomputeMentionRank(){mentionRank.clear();const text=$('#scriptText')?.value||'';for(const line of text.split('\n')){const m=line.trim().match(/^@(.+?)(?::)?$/);if(!m)continue;const c=resolveCharacter(m[1]);if(c)mentionRank.set(c.id,(mentionRank.get(c.id)||0)+1)}}
function highlightedLine(raw) {
  const text = raw.trimStart();
  if (text.startsWith('@')) {
    const character = resolveCharacter(text.slice(1).trim().replace(/:$/, ''));
    return `<span class="${character ? 'tok-person' : 'tok-person-unknown'}">${esc(raw)}</span>`;
  }
  if (text.startsWith('/')) {
    const command = text.match(/^\/(scena|azione|pausa|sfx|musica|ambiente)(?=\s|$)/i);
    if (!command) return `<span class="tok-azione">${esc(raw)}</span>`;
    const end = raw.length - text.length + command[0].length;
    return `<span class="tok-${command[1].toLowerCase()}">${esc(raw.slice(0, end))}</span>${esc(raw.slice(end))}`;
  }
  return esc(raw);
}
function positionScriptHighlight() {
  const editor = $('#scriptText');
  const viewport = $('#scriptViewport');
  viewport.style.inset = `${editor.clientTop}px auto auto ${editor.clientLeft}px`;
  viewport.style.width = `${editor.clientWidth}px`;
  viewport.style.height = `${editor.clientHeight}px`;
  syncScriptScroll();
}
function syncScriptScroll() {
  const editor = $('#scriptText');
  $('#scriptHighlight').style.transform = `translate(${-editor.scrollLeft}px, ${-editor.scrollTop}px)`;
}
function paintScript() {
  const editor = $('#scriptText');
  const highlight = $('#scriptHighlight');
  highlight.innerHTML = editor.value.split('\n').map(highlightedLine).join('\n') +
    (editor.value.endsWith('\n') ? '\u200b' : '');
  positionScriptHighlight();
}
function mentionContext(){const ta=$('#scriptText'),before=ta.value.slice(0,ta.selectionStart);const line=before.slice(before.lastIndexOf('\n')+1);const m=line.match(/^\s*@([^\n]*)$/);return m?{term:m[1],start:ta.selectionStart-m[1].length-1}:null}
function mentionCandidates(term){const k=normalizeTag(term);return charNames().filter(c=>normalizeTag(c.name).split(/\s+/).some(w=>w.startsWith(k))||normalizeTag(c.name).includes(k)).sort((a,b)=>(mentionRank.get(b.id)||0)-(mentionRank.get(a.id)||0)||a.name.localeCompare(b.name,'it')).slice(0,12)}
function showMentions(){const menu=$('#mentionMenu'),ctx=mentionContext();if(ctx&&mentionDismissedAt===ctx.start){menu.hidden=true;return}if(!ctx){menu.hidden=true;return}const candidates=mentionCandidates(ctx.term);if(!candidates.length){menu.hidden=true;return}state.mentionIndex=clamp(state.mentionIndex,0,candidates.length-1);menu.innerHTML=candidates.map((c,i)=>`<button type="button" class="mention-item ${i===state.mentionIndex?'focus':''}" data-mention="${c.id}"><span>@${esc(c.name)}</span><small>${mentionRank.get(c.id)||0} usi</small></button>`).join('');menu.hidden=false;const ta=$('#scriptText'),before=ta.value.slice(0,ta.selectionStart),row=before.split('\n').length-1;menu.style.top=Math.min(ta.offsetTop+18+row*25.2-ta.scrollTop,ta.offsetTop+ta.clientHeight-20)+'px';menu.style.left=(ta.offsetLeft+30)+'px';menu.querySelectorAll('[data-mention]').forEach(btn=>btn.onmousedown=e=>{e.preventDefault();acceptMention(btn.dataset.mention)})}
function acceptMention(id){const c=charNames().find(x=>x.id===id),ctx=mentionContext();if(!c||!ctx)return;const ta=$('#scriptText');ta.value=ta.value.slice(0,ctx.start)+'@'+c.name+ta.value.slice(ta.selectionStart);const pos=ctx.start+c.name.length+1;ta.focus();ta.setSelectionRange(pos,pos);mentionDismissedAt=ctx.start;$('#mentionMenu').hidden=true;onDraft()}

function scanDraft(){const known=new Map(charNames().map(c=>[c.name.toLowerCase(),c]));const actors=new Map(state.cast.actors.map(a=>[a.id,a.name]));const st={people:Object.fromEntries(charNames().map(c=>[c.name,{lines:0,words:0}])),actors:{},issues:[],blocks:0,words:0,lines:0};let speaker=null,scene='',inText=false;const rows=$('#scriptText').value.split('\n');rows.forEach((raw,i)=>{let t=raw.trim();if(!t){inText=false;return}if(t.startsWith('@')){speaker=resolveCharacter(t.slice(1).replace(/:$/,'').trim());if(!speaker)st.issues.push({row:i+1,level:'error',message:'Personaggio non riconosciuto: '+t});inText=false;return}if(t.startsWith('/')){speaker=null;inText=false;return}if(speaker){if(!inText){st.lines++;st.people[speaker.name]??={lines:0,words:0};st.people[speaker.name].lines++;const id=state.data?.overrides?.find(x=>x.character_id===speaker.id)?.actor_id||speaker.actor_id;const actor=actors.get(id)||'Non assegnato';st.actors[actor]??={lines:0,words:0};st.actors[actor].lines++}const n=t.split(/\s+/).length;st.words+=n;st.people[speaker.name].words+=n;const who=state.data?.overrides?.find(x=>x.character_id===speaker.id)?.actor_id||speaker.actor_id;const a=actors.get(who)||'Non assegnato';if(st.actors[a])st.actors[a].words+=n;inText=true}else inText=false});return st}
function renderStats(){if(!state.pid)return;const st=scanDraft();const entries=Object.entries(st.people).sort((a,b)=>b[1].lines-a[1].lines);$('#scriptStats').innerHTML=`<div class="stat-number"><div class="stat-card"><strong>${entries.length}</strong><small>Personaggi</small></div><div class="stat-card"><strong>${st.lines}</strong><small>Battute</small></div><div class="stat-card"><strong>${st.words}</strong><small>Parole</small></div><div class="stat-card"><strong>${Object.keys(st.actors).length}</strong><small>Doppiatori</small></div></div><h4>Personaggi</h4>${entries.map(([name,v])=>`<div class="stat-row"><div class="stat-label"><span>${esc(name)}</span><span>${v.lines} battute</span></div><div class="bar"><div style="width:${100*v.lines/Math.max(st.lines,1)}%"></div></div></div>`).join('')||'<p class="footnote">Nessun personaggio nel copione.</p>'}<h4>Distribuzione doppiatori</h4>${Object.entries(st.actors).map(([name,v])=>`<div class="stat-row"><div class="stat-label"><span>${esc(name)}</span><span>${v.lines} battute</span></div><div class="bar"><div style="width:${100*v.lines/Math.max(st.lines,1)}%"></div></div></div>`).join('')}`}
function renderIssues(){if(!state.pid)return;const arr=scanDraft().issues;$('#issueCount').textContent=`${arr.length} tag da verificare ▾`;$('#issues').innerHTML=arr.length?arr.map(i=>`<div class="issue ${i.level}"><span>${i.level==='error'?'⛔':'⚠'} Riga ${i.row}: ${esc(i.message)}</span><button data-row="${i.row}">Vai al punto</button></div>`).join(''):'<div class="issue">✓ Tutti i tag personaggio sono riconosciuti.</div>';$$('#issues [data-row]').forEach(el=>el.onclick=()=>jumpToLine(+el.dataset.row))}
function jumpToLine(n){const ta=$('#scriptText'),lines=ta.value.split('\n'),idx=lines.slice(0,n-1).reduce((s,x)=>s+x.length+1,0);ta.focus();ta.setSelectionRange(idx,idx+lines[n-1].length);ta.scrollTop=idx/Math.max(ta.value.length,1)*ta.scrollHeight}
function insertAtCursor(text){const el=$('#scriptText'),start=el.selectionStart,end=el.selectionEnd;el.value=el.value.slice(0,start)+text+el.value.slice(end);el.selectionStart=el.selectionEnd=start+text.length;el.focus();onDraft()}
function onDraft(){recomputeMentionRank();paintScript();showMentions();updateScriptSearch();state.dirty=true;dirtyUI();renderStats();renderIssues();renderCharacterRail()}
async function saveScript(){if(!state.pid)return;const text=$('#scriptText').value;const prev=await send(`/projects/${state.pid}/script/preview`,{text,expected_revision:state.data.project.revision});const changed=prev.plan.filter(x=>x.kind!=='unchanged');let html=`<p><b>${changed.length} cambiamenti</b>: ${prev.plan.filter(x=>x.kind==='added').length} nuove, ${prev.plan.filter(x=>x.kind==='modified').length} modificate, ${prev.plan.filter(x=>x.kind==='removed').length} rimosse.</p><p>Le take originali sono conservate. Le clip delle battute modificate vengono rimosse dalla timeline senza spostare le altre.</p>`;if(changed.length)html+=`<div style="max-height:240px;overflow:auto">${changed.slice(0,35).map(x=>`<div class="issue">${x.kind==='removed'?'Rimossa':x.kind==='added'?'Nuova':'Modificata'}: ${esc((x.new?.text||x.old_text||'').slice(0,120))}</div>`).join('')}</div>`;const unknownTags=prev.issues.filter(issue=>issue.code==='unknown_character');if(unknownTags.length)html+=`<p>Le battute con questi tag resteranno escluse dal doppiaggio.</p><ul>${unknownTags.map(issue=>`<li>Riga ${issue.row} · ${esc(issue.message)}</li>`).join('')}</ul>`;const yes=await modal('Conferma salvataggio sceneggiatura',html);if(!yes)return;const r=await send(`/projects/${state.pid}/script/save`,{text,expected_revision:state.data.project.revision});await refresh();notify(`Sceneggiatura salvata · revisione ${r.revision}`)}
async function newProject(){const name=prompt('Nome del nuovo episodio:','Episodio 01');if(!name?.trim())return;const r=await send('/projects',{title:name});await openProject(r.project_id)}
async function demo(){const r=await send('/projects',{title:'Episodio demo'});const a=await send('/actors',{name:'Marco '+r.project_id.slice(0,3)});const b=await send('/actors',{name:'Luca '+r.project_id.slice(0,3)});const c=await send('/characters',{name:'Professore '+r.project_id.slice(0,3),actor_id:a.id});const d=await send('/characters',{name:'Alunno '+r.project_id.slice(0,3),actor_id:b.id});await openProject(r.project_id);const code=r.project_id.slice(0,3);$('#scriptText').value=`/scena 1 - AULA\n\n/azione Il professore entra in classe con il registro.\n\n@Professore ${code}\nRagazzi, oggi interroghiamo!\n\n/pausa 1.5\n\n@Alunno ${code}\nProf, ma oggi c'è la verifica!\n\n/sfx campanella\n\n@Professore ${code}\nAllora interroghiamo due volte!`;onDraft();await saveScript()}
function renderCast(){if(!state.data)return;const {actors,characters}=state.cast;$('#actorList').innerHTML=actors.map(a=>`<div class="cast-row"><b>${esc(a.name)}</b><small>${characters.filter(c=>c.actor_id===a.id).length} personaggi</small><button class="muted" data-rename-actor="${a.id}" title="Rinomina doppiatore">✎</button><button class="muted" data-delete-actor="${a.id}" title="Elimina doppiatore">✕</button></div>`).join('')||'<p class="footnote">Nessun doppiatore.</p>';$('#characterActor').innerHTML='<option value="">Senza assegnazione</option>'+actors.map(a=>`<option value="${a.id}">${esc(a.name)}</option>`).join('');$('#characterList').innerHTML=characters.map(c=>`<div class="cast-row"><b>${esc(c.name)}</b><select class="cast-actor" data-cid="${c.id}"><option value="">Non assegnato</option>${actors.map(a=>`<option value="${a.id}" ${c.actor_id===a.id?'selected':''}>${esc(a.name)}</option>`).join('')}</select><button class="muted" data-rename="${c.id}" title="Rinomina personaggio">✎</button><button class="muted" data-delete-character="${c.id}" title="Elimina personaggio">✕</button></div>`).join('')||'<p class="footnote">Nessun personaggio.</p>';$$('.cast-actor').forEach(el=>el.onchange=()=>guard(async()=>{await send('/characters/'+el.dataset.cid,{actor_id:el.value||null},'PATCH');await refresh()}));$$('[data-rename-actor]').forEach(el=>el.onclick=()=>guard(async()=>{const actor=actors.find(a=>a.id===el.dataset.renameActor);if(!actor)return;const next=prompt('Nuovo nome del doppiatore:',actor.name);if(!next?.trim()||next.trim()===actor.name)return;await send(`/actors/${actor.id}`,{name:next.trim()},'PATCH');await reloadProject();notify('Doppiatore rinominato')}));
$$('[data-rename]').forEach(el=>el.onclick=()=>guard(async()=>{const cid=el.dataset.rename;const prev=characters.find(c=>c.id===cid);const next=prompt('Nuovo nome del personaggio:',prev?.name||'');if(!next?.trim()||next===prev.name)return;await send(`/characters/${cid}`,{name:next.trim()},'PATCH');await reloadProject();notify('Personaggio rinominato: aggiorna i riferimenti @ nel copione se necessario')}));
$$('[data-delete-actor]').forEach(el=>el.onclick=()=>guard(async()=>{const actor=actors.find(a=>a.id===el.dataset.deleteActor);if(!actor)return;
if(!await modal('Eliminare doppiatore?',`<p>Eliminare <b>${esc(actor.name)}</b> dal cast globale? La cancellazione sarà impedita se è ancora assegnato a un personaggio o episodio.</p>`))return;
await api('/actors/'+actor.id,{method:'DELETE'});await refresh();notify('Doppiatore eliminato') }));
$$('[data-delete-character]').forEach(el=>el.onclick=()=>guard(async()=>{const person=characters.find(c=>c.id===el.dataset.deleteCharacter);if(!person)return;
if(!await modal('Eliminare personaggio?',`<p>Eliminare <b>${esc(person.name)}</b> dal cast globale? Il programma bloccherà la cancellazione se compare in una sceneggiatura, anche archiviata.</p>`))return;
await api('/characters/'+person.id,{method:'DELETE'});await refresh();notify('Personaggio eliminato') }));
  wireCharacterAvatars();
}

function wireCharacterAvatars(){
 const list=$('#characterList');if(!list)return;
 list.querySelectorAll('[data-cid]').forEach(select=>{
   const row=select.closest('.cast-row'),cid=select.dataset.cid,c=charNames().find(x=>x.id===cid);
   if(!row||!c||row.querySelector('[data-upload-avatar]'))return;
   const icon=document.createElement('button');icon.type='button';icon.className='avatar-edit';
   icon.title='Scegli immagine personaggio';icon.dataset.uploadAvatar=cid;
   icon.innerHTML=c.avatar_url?`<img src="${esc(c.avatar_url)}" alt="">`:`<span>${esc(c.name.slice(0,2).toUpperCase())}</span>`;
   row.insertBefore(icon,row.firstChild);
   icon.onclick=()=>{
     const file=document.createElement('input');file.type='file';file.accept='image/png,image/jpeg,image/webp';
     file.onchange=()=>guard(async()=>{
       const selected=file.files?.[0];if(!selected)return;
       if(selected.size>1_500_000)throw Error('Immagine troppo grande: massimo 1,5 MB');
       const fd=new FormData();fd.append('file',selected);
       await api(`/characters/${cid}/avatar`,{method:'POST',body:fd});
       await reloadProject();renderCast();renderCharacterRail();notify('Icona personaggio aggiornata');
     });
     file.click();
   };
 });
}
function renderRecording(){if(!state.data)return;
 const lines=state.data.lines,actors=state.cast.actors,af=$('#actorFilter').value;
 $('#actorFilter').innerHTML='<option value="">Tutti i doppiatori</option>'+actors.map(a=>`<option value="${a.id}">${esc(a.name)}</option>`).join('');$('#actorFilter').value=af;
 const f=$('#recordFilter').value;const words=($('#recordSearch')?.value||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLocaleLowerCase('it').trim().split(/\s+/).filter(Boolean);const visible=lines.filter(l=>(!af||(l.override_actor||l.global_actor)===af)&&(!f||(f==='missing'?!l.takes.length:f==='provisional'&&l.takes.some(t=>t.provisional)))&&words.every(word=>(l.text+' '+(l.character||'')+' '+(l.scene||'')).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLocaleLowerCase('it').includes(word)));
 const recorded=lines.filter(l=>l.takes.length).length,pct=lines.length?Math.round(recorded/lines.length*100):0;
 $('#recordProgressLabel').textContent=`Doppiaggio episodio: ${recorded}/${lines.length} battute · ${pct}%`;$('#recordProgressFill').style.width=pct+'%';
 $('#recordLines').innerHTML=visible.map(l=>`<div class="line-card ${l.takes.length?'done':'missing'} ${state.selectedLine===l.id?'active':''}" data-line="${l.id}"><strong>${esc(l.character||'NON ASSEGNATO')} · ${esc(l.scene)}</strong><p>${esc(l.text)}</p><small>${l.takes.length} take ${l.status==='rerecord'?'· ⏳ Nuova voce richiesta':''}</small></div>`).join('')||'<div class="placeholder">Nessuna battuta corrisponde ai filtri.</div>';
 $$('[data-line]').forEach(el=>el.onclick=()=>{state.selectedLine=el.dataset.line;renderRecording()});const line=lines.find(l=>l.id===state.selectedLine);
 if(!line){$('#recordDetail').innerHTML='<div class="placeholder">Seleziona una battuta per registrare o importare una take.</div>';return}
 $('#recordDetail').innerHTML=`<div class="take-studio-head"><span class="eyebrow">${esc(line.scene)}</span><h3>${esc(line.character)}</h3><div class="line-phrase">${esc(line.text)}</div><span class="take-count">${line.takes.length} take disponibili</span></div><div class="record-actions modern-recorder"><button id="recordStart" class="record-primary" title="Registra">● <span>Registra</span></button><button id="recordStop" class="record-stop" disabled>■ <span>Ferma</span></button><label class="file-pick">Scegli file<input id="takeFile" type="file" accept="audio/*" hidden></label></div><div id="recordStatus" class="record-status" aria-live="polite"></div><div class="take-section-heading">TAKE DISPONIBILI</div>${line.takes.map(t=>`<div class="take-row modern-take"><div class="take-meta"><b>${esc(t.name)}</b><small>${esc(t.origin)} · ${Number(t.duration).toFixed(2)}s</small></div><div class="take-listen"><audio controls preload="metadata" src="/api/v2/takes/${t.id}/audio"></audio></div><div class="take-quick-actions"><button type="button" class="take-state-btn ${t.provisional?'is-on':''}" data-temp="${t.id}" aria-pressed="${!!t.provisional}" title="${t.provisional?'Rimuovi stato provvisorio':'Contrassegna come provvisoria'}">${t.provisional?'◌ Provvisoria ✓':'◌ Provvisoria'}</button><button type="button" class="take-state-btn ${t.preferred?'is-preferred':''}" data-pref="${t.id}" title="Imposta come preferita">${t.preferred?'★ Preferita':'☆ Preferita'}</button><button class="take-delete" title="Archivia take senza eliminare il file originale" data-delete-take="${t.id}">✕</button></div></div>`).join('')||'<p class="footnote">Nessuna registrazione ancora disponibile.</p>'}`
 $$('[data-pref]').forEach(el=>el.onclick=()=>guard(async()=>{await send(`/takes/${el.dataset.pref}/preferred`,{preferred:true},'PATCH');await reloadProject();notify('Take selezionata')}));
 $$('[data-temp]').forEach(el=>el.onclick=()=>guard(async()=>{await send(`/takes/${el.dataset.temp}`,{provisional:el.getAttribute('aria-pressed')!=='true'},'PATCH');await reloadProject()}));
 $$('[data-delete-take]').forEach(el=>el.onclick=()=>guard(async()=>{if(!await modal('Archivia take?','<p>La take non sarà più nella battuta; il file verrà spostato nell’archivio deleted_takes, non cancellato definitivamente.</p>'))return;await api(`/takes/${el.dataset.deleteTake}`,{method:'DELETE'});const current=state.data.lines.find(l=>l.id===state.selectedLine);if(current)current.takes=current.takes.filter(t=>t.id!==el.dataset.deleteTake);renderRecording();await reloadProject();notify('Take archiviata')}));
 $('#takeFile').onchange=()=>{if($('#takeFile').files.length)guard(uploadTake)};$('#recordStart').onclick=()=>guard(startRecording);$('#recordStop').onclick=()=>guard(stopRecording);
 // Waveform generation intentionally disabled in Doppiaggio for fast recordings.
}
let recorder=null,micStream=null,micParts=[],recordStartedAt=0;
async function startRecording(){if(!navigator.mediaDevices?.getUserMedia)throw Error('Microfono disponibile solo su localhost o HTTPS');micStream=await navigator.mediaDevices.getUserMedia({audio:true});const mime=MediaRecorder.isTypeSupported('audio/webm')?'audio/webm':'';recorder=new MediaRecorder(micStream,mime?{mimeType:mime}:{});micParts=[];recorder.ondataavailable=e=>{if(e.data.size)micParts.push(e.data)};recorder.start();recordStartedAt=performance.now();$('#recordStart').disabled=true;$('#recordStop').disabled=false;$('#recordStatus').textContent='● Registrazione in corso…'}
async function stopRecording(){if(!recorder||recorder.state!=='recording')return;const lineid=state.selectedLine;const provisional=false;const promise=new Promise(resolve=>recorder.onstop=resolve);recorder.stop();await promise;micStream.getTracks().forEach(t=>t.stop());recorder=null;let blob=new Blob(micParts,{type:'audio/webm'});const fd=new FormData();fd.append('file',blob,'registrazione.webm');fd.append('origin','recorded');fd.append('provisional',String(provisional));fd.append('duration_hint',String(Math.max(.05,(performance.now()-recordStartedAt)/1000)));$('#recordStatus').textContent='Salvataggio take…';await api(`/lines/${lineid}/takes`,{method:'POST',body:fd});await reloadProject();notify('Registrazione salvata')}
async function uploadTake(){const f=$('#takeFile').files[0];if(!f)throw Error('Seleziona un file audio');const fd=new FormData();fd.append('file',f);fd.append('origin','imported');fd.append('provisional','false');await api(`/lines/${state.selectedLine}/takes`,{method:'POST',body:fd});await reloadProject();notify('Take importata')}
async function reloadProject(){state.data=await api(`/projects/${state.pid}`);state.cast=state.data.cast;renderCharacterRail();renderStats();renderIssues();if(state.view==='timeline')renderTimeline();else if(state.view==='record')renderRecording();else if(state.view==='sounds')renderSounds();else if(state.view==='cast')renderCast()}
let libraryPlayer=null,libraryCurrent=null;
const decodedCache=new Map();const waveTasks=new Map();
async function blobDuration(blob){return new Promise(resolve=>{const a=document.createElement('audio'),url=URL.createObjectURL(blob);a.preload='metadata';a.onloadedmetadata=()=>{const d=a.duration;URL.revokeObjectURL(url);resolve(Number.isFinite(d)&&d>0?d:0)};a.onerror=()=>{URL.revokeObjectURL(url);resolve(0)};a.src=url;setTimeout(async()=>{if(Number.isFinite(a.duration)&&a.duration>0)return;try{const ctx=new (window.AudioContext||window.webkitAudioContext)();const decoded=await ctx.decodeAudioData(await blob.arrayBuffer());resolve(decoded.duration);await ctx.close()}catch{resolve(0)}URL.revokeObjectURL(url)},1800)})}
async function audioSamples(src){if(decodedCache.has(src))return decodedCache.get(src);if(waveTasks.has(src))return waveTasks.get(src);const waveformUrl=src.replace(/\/audio$/, '/waveform');const task=(async()=>{let values=null;try{const res=await fetch(waveformUrl);if(res.ok)values=(await res.json()).peaks}catch(e){}if(!values)throw Error('Anteprima forma d’onda non disponibile');decodedCache.set(src,values);if(decodedCache.size>220)decodedCache.delete(decodedCache.keys().next().value);return values})();waveTasks.set(src,task);try{return await task}finally{waveTasks.delete(src)}}
function paintWave(canvas,arr,color='#f5eaff'){
 const ctx=canvas.getContext('2d');if(!ctx||!Array.isArray(arr)||!arr.length)return;
 const displayWidth=Math.max(1,Math.round(canvas.getBoundingClientRect().width));
 const displayHeight=Math.max(1,Math.round(canvas.getBoundingClientRect().height));
 const ratio=Math.min(window.devicePixelRatio||1,2);
 canvas.width=Math.max(1,Math.round(displayWidth*ratio));canvas.height=Math.max(1,Math.round(displayHeight*ratio));
 const w=canvas.width,h=canvas.height;ctx.clearRect(0,0);ctx.fillStyle=color;
 const columns=Math.max(1,Math.floor(w/2)),stride=w/columns;
 // Bin by maximum peak, not by simple subsampling: short transient sounds stay visible.
 for(let col=0;col<columns;col++){
   const from=Math.floor(col*arr.length/columns);
   const to=Math.max(from+1,Math.ceil((col+1)*arr.length/columns));
   let max=0;for(let i=from;i<Math.min(to,arr.length);i++)max=Math.max(max,Number(arr[i])||0);
   const amplitude=Math.max(1,Math.min(1,max)*h*.83);
   ctx.fillRect(col*stride,(h-amplitude)/2,Math.max(1.1*ratio,stride*.75),amplitude);
 }
}
const waveQueue=[];let waveLoading=0;
const waveformObserver=typeof IntersectionObserver!=='undefined'?new IntersectionObserver(entries=>{for(const entry of entries){if(entry.isIntersecting){waveformObserver.unobserve(entry.target);waveQueue.push(entry.target)}}pumpWaveQueue()},{root:null,rootMargin:'250px'}):null;
function pumpWaveQueue(){while(waveLoading<4&&waveQueue.length){const canvas=waveQueue.shift();if(!canvas.isConnected)continue;const [kind,id]=canvas.dataset.wave.split(':');const src=kind==='take'?`/api/v2/takes/${id}/audio`:`/api/v2/sounds/${id}/audio`;waveLoading++;audioSamples(src).then(a=>{if(canvas.isConnected)paintWave(canvas,a)}).catch(()=>{if(canvas.isConnected){const cx=canvas.getContext('2d');cx.fillStyle='#b46a76';cx.font='11px system-ui';cx.fillText('Forma d’onda non disponibile',8,24)}}).finally(()=>{waveLoading--;pumpWaveQueue()})}}
function renderWaveforms(root=document){root.querySelectorAll('canvas[data-wave]').forEach(canvas=>{if(canvas.dataset.waveInit)return;canvas.dataset.waveInit='1';if(waveformObserver)waveformObserver.observe(canvas);else{waveQueue.push(canvas);pumpWaveQueue()}if(canvas.dataset.wave.startsWith('sound:')){const id=canvas.dataset.wave.split(':')[1];canvas.onclick=e=>{if(!libraryPlayer||libraryCurrent!==id)toggleLibrarySound(id,true);const fraction=clamp((e.clientX-canvas.getBoundingClientRect().left)/canvas.getBoundingClientRect().width,0,1);const audio=libraryPlayer;if(audio){const seek=()=>{if(Number.isFinite(audio.duration)){audio.currentTime=fraction*audio.duration;audio.play().catch(()=>{})}};if(audio.readyState>=1)seek();else audio.addEventListener('loadedmetadata',seek,{once:true})}}}})}
function updateSoundSeek(){
 if(!libraryPlayer||!libraryCurrent)return;
 const duration=Number.isFinite(libraryPlayer.duration)?libraryPlayer.duration:0;
 document.querySelectorAll(`[data-seek-sound="${libraryCurrent}"]`).forEach(sl=>{
   if(document.activeElement===sl&&sl.dataset.scrubbing==='1')return;
   sl.value=duration?String(Math.round(1000*libraryPlayer.currentTime/duration)):'0';
   sl.setAttribute('aria-valuetext',`${Math.floor(libraryPlayer.currentTime)} secondi su ${Math.floor(duration)} secondi`);
 });
}
function connectSoundSeek(root=document){
 root.querySelectorAll('[data-seek-sound]').forEach(sl=>{
   sl.addEventListener('pointerdown',()=>sl.dataset.scrubbing='1');
   sl.addEventListener('pointerup',()=>sl.dataset.scrubbing='0');
   sl.addEventListener('change',()=>sl.dataset.scrubbing='0');
   sl.addEventListener('input',()=>{
     const id=sl.dataset.seekSound;
     if(libraryCurrent!==id||!libraryPlayer){toggleLibrarySound(id,true)}
     const a=libraryPlayer,position=Number(sl.value)/1000;
     const seek=()=>{if(Number.isFinite(a.duration)&&a.duration>0){a.currentTime=position*a.duration;updateSoundSeek()}};
     if(a.readyState>=1)seek();else a.addEventListener('loadedmetadata',seek,{once:true});
   });
 });
 updateSoundSeek();
}
function toggleLibrarySound(id,force=false){if(libraryPlayer&&libraryCurrent===id&&!force){if(libraryPlayer.paused)libraryPlayer.play().catch(()=>{});else libraryPlayer.pause();updateSoundButtons();return}if(libraryPlayer)libraryPlayer.pause();libraryCurrent=id;libraryPlayer=new Audio(`/api/v2/sounds/${id}/audio`);libraryPlayer.preload='metadata';libraryPlayer.onplay=updateSoundButtons;libraryPlayer.onpause=updateSoundButtons;libraryPlayer.onended=()=>{updateSoundButtons();updateSoundSeek()};libraryPlayer.ontimeupdate=updateSoundSeek;libraryPlayer.onloadedmetadata=updateSoundSeek;libraryPlayer.play().catch(()=>notify('Formato non riproducibile nel browser',true));updateSoundButtons()}
function updateSoundButtons(){$$('[data-play-sound]').forEach(b=>b.textContent=libraryCurrent===b.dataset.playSound&&libraryPlayer&&!libraryPlayer.paused?'⏸':'▶');$$('[data-play-bank]').forEach(b=>b.textContent=libraryCurrent===b.dataset.playBank&&libraryPlayer&&!libraryPlayer.paused?'⏸':'▶')}
function soundMatches(sound,query){
 const normalize=s=>String(s||'').toLocaleLowerCase('it').normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[^a-z0-9]+/g,' ').trim();
 const terms=normalize(query).split(/\s+/).filter(Boolean);
 const hay=normalize(sound.name+' '+(sound.tag||''));
 return terms.every(t=>hay.includes(t));
}
function renderSounds(){if(!state.data)return;const sounds=state.data.sounds;$('#soundCount').textContent=`(${sounds.length})`;const q=$('#soundSearch').value.toLowerCase();$('#soundList').innerHTML=sounds.filter(s=>soundMatches(s,q)).slice(0,300).map(s=>`<div class="sound-row"><div class="sound-info"><b>${esc(s.name)}</b><div><small>${esc(s.kind)} · </small><span class="tag">${s.tag?'/'+esc(s.tag):'senza tag'}</span></div><input class="sound-seek" data-seek-sound="${s.id}" type="range" min="0" max="1000" value="0" step="1" aria-label="Posizione riproduzione di ${esc(s.name)}" title="Trascina per avanzare o tornare indietro nell’anteprima"></div><button data-play-sound="${s.id}" class="muted">▶</button><button data-edit-sound="${s.id}" class="muted">Tag</button></div>`).join('');$$('[data-play-sound]').forEach(el=>el.onclick=()=>toggleLibrarySound(el.dataset.playSound));$$('[data-edit-sound]').forEach(el=>el.onclick=()=>guard(async()=>{const sound=sounds.find(s=>s.id===el.dataset.editSound);let tag=prompt('Tag associato a '+sound.name,sound.tag||'');if(tag===null)return;let path=prompt('File audio associato (per cambiarlo indica il percorso completo):',sound.path);if(path===null)return;await send(`/sounds/${sound.id}`,{tag:tag||null,path:path},'PATCH');await reloadProject();notify('Collegamento audio aggiornato')}));connectSoundSeek($('#soundList'));updateSoundButtons()}

function sourceDuration(cl){if(cl.source_type==='take'){for(const l of state.data.lines){const t=l.takes.find(t=>t.id===cl.source_id);if(t)return t.duration}}const snd=state.data.sounds.find(s=>s.id===cl.source_id);return snd?.duration||Math.max(cl.offset+cl.duration*cl.speed,cl.duration)}
function checkpoint(){if(!state.pid)return;state.history.push(JSON.stringify(state.data.clips));if(state.history.length>70)state.history.shift();state.future=[]}
async function restoreState(json){const clips=JSON.parse(json);await send(`/projects/${state.pid}/timeline-state`,{clips},'PUT');await reloadProject()}
async function undoTimeline(){if(!state.history.length)return notify('Nessuna modifica da annullare');state.future.push(JSON.stringify(state.data.clips));await restoreState(state.history.pop());notify('Modifica annullata')}
async function redoTimeline(){if(!state.future.length)return notify('Nessuna modifica da ripristinare');state.history.push(JSON.stringify(state.data.clips));await restoreState(state.future.pop());notify('Modifica ripristinata')}
function clearSelection(){state.selected.clear();$$('.clip.selected').forEach(e=>e.classList.remove('selected'));$('#clipInfo').textContent='Nessuna clip selezionata'}
function timelineTimeAt(e,element){return Math.max(0,(e.clientX-element.getBoundingClientRect().left-125)/state.zoom)}
function seekTimeline(position){state.playhead=Math.max(0,position);if(state.playing)playTimeline();else drawPlayhead()}
function zoomAtPlayhead(next){const scroller=$('#timelineScroller'),old=state.zoom;const point=125+state.playhead*old-scroller.scrollLeft;state.zoom=clamp(next,30,250);renderTimeline();scroller.scrollLeft=Math.max(0,125+state.playhead*state.zoom-point)}
function renderTimelineSoundBank(){const out=$('#timelineSoundItems');if(!out||!state.data)return;const q=($('#timelineSoundSearch').value||'').toLowerCase();out.innerHTML=state.data.sounds.filter(x=>soundMatches(x,q)).slice(0,80).map(x=>`<div class="bank-item" draggable="true" data-sound-drag="${x.id}" title="Trascina sulla traccia audio">♫ ${esc(x.name)} <small>${esc(x.kind)}</small><button type="button" class="bank-play" draggable="false" data-play-bank="${x.id}">▶</button><input type="range" class="bank-seek" data-seek-sound="${x.id}" min="0" max="1000" value="0" step="1" draggable="false" aria-label="Cerca in ${esc(x.name)}"></div>`).join('');$$('[data-play-bank]').forEach(el=>el.onclick=e=>{e.stopPropagation();toggleLibrarySound(el.dataset.playBank)});connectSoundSeek(out);out.querySelectorAll('.bank-seek').forEach(x=>x.onpointerdown=e=>e.stopPropagation());$$('[data-sound-drag]').forEach(e=>e.ondragstart=event=>event.dataTransfer.setData('application/x-maf-sound',e.dataset.soundDrag))}
function activeLinesByTake(){const x={};state.data.lines.forEach(l=>l.takes.forEach(t=>x[t.id]={line:l,take:t}));return x}
function clipName(q,idx){if(q.source_type==='take'){const l=idx[q.source_id]?.line;return l?`${l.character}: ${l.text.slice(0,23)}`:'Take'}return state.data.sounds.find(s=>s.id===q.source_id)?.name||'Suono'}
const supportedExternalAudio=/\.(wav|mp3|m4a|ogg|flac|aac)$/i;
function isTimelineFileDrop(event){
  return !!event.dataTransfer && [...(event.dataTransfer.types||[])].includes('Files');
}
async function importFilesOnTimeline(event,lane){
  if(!state.pid)throw Error('Apri prima un progetto');
  const files=[...(event.dataTransfer?.files||[])];
  if(!files.length)return;
  const unsupported=files.filter(f=>!supportedExternalAudio.test(f.name));
  if(unsupported.length)throw Error('Formati non supportati: '+unsupported.map(f=>f.name).join(', '));
  const tid=lane.dataset.track;
  let position=timelineTimeAt(event,lane),uploaded=0;
  const previous=JSON.stringify(state.data.clips);
  let failed=null;
  try{
    for(const file of files){
      if(file.size>200_000_000)throw Error(file.name+': limite 200 MB');
      const form=new FormData();form.append('file',file,file.name);
      form.append('track_id',tid);form.append('start',String(position));
      const added=await api(`/projects/${state.pid}/clips/import`,{method:'POST',body:form});
      uploaded++;position+=added.duration;
    }
  }catch(error){failed=error}
  if(uploaded){
    state.history.push(previous);if(state.history.length>70)state.history.shift();state.future=[];
    await reloadProject();notify(`${uploaded} file audio importati nella timeline`);
  }
  if(failed)throw Error(`${uploaded} file importati. ${failed.message}`);
}
function renderTimeline(){if(!state.data)return;const canvas=$('#timelineCanvas');const z=state.zoom;const tracks=state.data.tracks;const clips=state.data.clips;const scroller=$('#timelineScroller');const visibleWidth=Math.max(600,scroller.clientWidth-2);const width=Math.max(visibleWidth,Math.ceil(Math.max(40,...clips.map(c=>c.start+c.duration+6)))*z+140);canvas.style.width=width+'px';canvas.innerHTML='';const ruler=document.createElement('div');ruler.className='time-ruler';ruler.style.width=width+'px';const tc=document.createElement('span');tc.id='timeReadout';tc.className='ruler-timecode';tc.textContent=timeFmt(state.playhead);ruler.append(tc);for(let t=0;t<width/z;t+=5){let tick=document.createElement('div');tick.className='tick';tick.style.left=(125+t*z)+'px';tick.textContent=timeFmt(t).slice(0,5);ruler.append(tick)}ruler.onpointerdown=e=>{if(e.button!==0)return;e.preventDefault();const resume=state.playing;if(resume)stopPlayback();state.playhead=timelineTimeAt(e,ruler);drawPlayhead();const move=ev=>{state.playhead=timelineTimeAt(ev,ruler);drawPlayhead()};const up=()=>{window.removeEventListener('pointermove',move);window.removeEventListener('pointerup',up);if(resume)playTimeline()};window.addEventListener('pointermove',move);window.addEventListener('pointerup',up,{once:true})};canvas.append(ruler);const idx=activeLinesByTake();tracks.forEach(tr=>{const lane=document.createElement('div');lane.className='track-lane';lane.dataset.track=tr.id;lane.style.width=width+'px';lane.style.backgroundSize=(z*5)+'px 100%';const label=document.createElement('div');label.className='track-label'+(state.activeTrack===tr.id?' active':'');label.innerHTML=`<b>${esc(tr.name)}</b><div class="track-controls"><button type="button" class="track-toggle ${tr.muted?'enabled':''}" data-mute="${tr.id}" title="Muto — disattiva questa traccia" aria-pressed="${!!tr.muted}">M</button><button type="button" class="track-toggle ${tr.solo?'enabled solo':''}" data-solo="${tr.id}" title="Solo — ascolta solo le tracce con S attivo" aria-pressed="${!!tr.solo}">S</button><small>♪ ${tr.volume} dB</small></div>`;label.onclick=e=>{if(e.target.closest('button'))return;state.activeTrack=tr.id;$$('.track-label').forEach(x=>x.classList.toggle('active',x.parentElement.dataset.track===tr.id))};label.querySelector('[data-mute]').onclick=e=>{e.stopPropagation();guard(async()=>{const value=!tr.muted;await send(`/tracks/${tr.id}/state`,{muted:value},'PATCH');tr.muted=+value;syncTrackAudio();renderTimeline()})};label.querySelector('[data-solo]').onclick=e=>{e.stopPropagation();guard(async()=>{const value=!tr.solo;await send(`/tracks/${tr.id}/state`,{solo:value},'PATCH');tr.solo=+value;syncTrackAudio();renderTimeline()})};label.oncontextmenu=e=>{e.preventDefault();openContext(e,[{label:'Volume traccia',fn:async()=>{let n=prompt('Volume traccia (dB)',tr.volume);if(n!==null){await send(`/tracks/${tr.id}`,{volume:Number(n)},'PATCH');await reloadProject();notify('Volume traccia aggiornato')}}},{label:'Elimina traccia',fn:async()=>{const count=state.data.clips.filter(c=>c.track_id===tr.id).length;const ok=await modal('Elimina traccia',`<p>Eliminare <b>${esc(tr.name)}</b> dalla timeline?</p><p>${count} clip verranno rimosse dal montaggio. Le registrazioni e i file audio originali rimarranno conservati.</p>`);if(!ok)return;checkpoint();await api(`/tracks/${tr.id}`,{method:'DELETE'});if(state.activeTrack===tr.id)state.activeTrack=null;state.selected.clear();await reloadProject();notify('Traccia eliminata; file sorgenti conservati')}}])};lane.append(label);clips.filter(c=>c.track_id===tr.id).forEach(cl=>{const el=document.createElement('div');el.className='clip'+(state.selected.has(cl.id)?' selected':'');el.style.cssText=`left:${125+cl.start*z}px;width:${Math.max(10,cl.duration*z)}px;background:${defColor[tr.kind]};`;el.dataset.cid=cl.id;el.innerHTML=`${cl.source_type==='take'&&idx[cl.source_id]?.line?.character_id?(()=>{const person=state.cast.characters.find(p=>p.id===idx[cl.source_id].line.character_id);return person?.avatar_url?`<img class="clip-avatar" src="${esc(person.avatar_url)}" alt="" loading="lazy">`: ''})():''}<div class="clip-title">${esc(clipName(cl,idx))}</div><div class="fade-in-visual" style="width:${cl.fade_in*z}px"></div><div class="fade-out-visual" style="width:${cl.fade_out*z}px"></div><div class="clip-gain" style="top:${clamp(27-cl.gain*.75,13,44)}px"></div><div class="clip-handle left" data-mode="left"></div><div class="clip-handle right" data-mode="right"></div><div class="fade-handle left" data-mode="fadein" title="Fade in"></div><div class="fade-handle right" data-mode="fadeout" title="Fade out"></div><div class="stretch-handle" data-mode="stretch" title="Modifica velocità">◇</div>`;el.addEventListener('pointerdown',onClipDown);el.addEventListener('contextmenu',e=>openClipContext(e,cl));lane.append(el)});lane.onclick=e=>{if(e.target===lane&&!suppressEmptyLaneClick){clearSelection();seekTimeline(timelineTimeAt(e,lane))}};
 lane.ondragenter=e=>{if(isTimelineFileDrop(e)){lane.classList.add('file-drop-target');e.preventDefault()}};
 lane.ondragleave=e=>{if(!lane.contains(e.relatedTarget))lane.classList.remove('file-drop-target')};
 lane.ondragover=e=>{if(isTimelineFileDrop(e)){e.preventDefault();e.dataTransfer.dropEffect='copy';lane.classList.add('file-drop-target')}else if(e.dataTransfer.types.includes('application/x-maf-sound'))e.preventDefault()};
 lane.ondrop=e=>guard(async()=>{e.preventDefault();e.stopPropagation();lane.classList.remove('file-drop-target');if(isTimelineFileDrop(e)){await importFilesOnTimeline(e,lane);return}const sid=e.dataTransfer.getData('application/x-maf-sound');const sound=state.data.sounds.find(s=>s.id===sid);if(!sound)return;const kind=state.data.tracks.find(x=>x.id===lane.dataset.track)?.kind;if(kind!==sound.kind){notify('Usa una traccia '+sound.kind+' per questo suono',true);return}checkpoint();await send(`/projects/${state.pid}/clips`,{source_type:'sound',source_id:sid,track_id:lane.dataset.track,start:timelineTimeAt(e,lane)});await reloadProject()});
 lane.addEventListener('contextmenu',e=>{if(e.target.closest('.clip'))return;e.preventDefault();const x=Math.max(0,(e.clientX-lane.getBoundingClientRect().left-125)/z);openEmptyContext(e,tr,x)});canvas.append(lane)});const marker=document.createElement('div');marker.id='playhead';marker.className='playhead';canvas.append(marker);drawPlayhead();renderTimelineSoundBank();preloadTimelineAudios()}
function drawPlayhead(){const head=$('#playhead');if(head){head.style.left=(125+state.playhead*state.zoom)+'px';head.style.height=(37+state.data.tracks.length*68)+'px'}$('#timeReadout').textContent=timeFmt(state.playhead)}
// Drag from the blank body of any track to select all overlapping clips.
// It runs on capture only for primary button and only when no clip/ruler/control was hit;
// middle-mouse pan, clip trim, track buttons and sound drop remain unchanged.
let marquee=null,suppressEmptyLaneClick=false;
function installTimelineMarquee(){
 const scroller=$('#timelineScroller'),canvas=$('#timelineCanvas');
 const reset=()=>{
   if(!marquee)return;
   marquee.box.remove();scroller.classList.remove('is-marquee-selecting');
   window.removeEventListener('pointermove',move,true);
   window.removeEventListener('pointerup',stop,true);
   window.removeEventListener('pointercancel',stop,true);
   window.removeEventListener('blur',stop,true);
   marquee=null;
 };
 const coords=e=>{
   const r=canvas.getBoundingClientRect();
   return {x:e.clientX-r.left,y:e.clientY-r.top};
 };
 const move=e=>{
   if(!marquee||e.pointerId!==marquee.pointerId)return;
   e.preventDefault();e.stopImmediatePropagation();
   const pt=coords(e);let left=Math.min(marquee.x,pt.x),top=Math.min(marquee.y,pt.y);
   let right=Math.max(marquee.x,pt.x),bottom=Math.max(marquee.y,pt.y);
   marquee.box.style.left=left+'px';marquee.box.style.top=top+'px';
   marquee.box.style.width=Math.max(1,right-left)+'px';marquee.box.style.height=Math.max(1,bottom-top)+'px';
   if(Math.hypot(e.clientX-marquee.startClientX,e.clientY-marquee.startClientY)>4)marquee.moved=true;
   if(!marquee.moved)return;
   const selected=new Set(marquee.additive?marquee.base:[]);
   canvas.querySelectorAll('.clip[data-cid]').forEach(el=>{
     const r=el.getBoundingClientRect(),c=canvas.getBoundingClientRect();
     const x1=r.left-c.left,x2=r.right-c.left,y1=r.top-c.top,y2=r.bottom-c.top;
     if(x2>=left&&x1<=right&&y2>=top&&y1<=bottom)selected.add(el.dataset.cid);
   });
   state.selected=selected;
   canvas.querySelectorAll('.clip[data-cid]').forEach(el=>el.classList.toggle('selected',selected.has(el.dataset.cid)));
   $('#clipInfo').textContent=selected.size+' clip selezionate · trascina le clip per spostarle insieme';
 };
 const stop=e=>{
   if(!marquee||e?.pointerId!==undefined&&e.pointerId!==marquee.pointerId)return;
   const moved=marquee.moved;
   if(moved){suppressEmptyLaneClick=true;setTimeout(()=>{suppressEmptyLaneClick=false},0)}
   reset();
 };
 scroller.addEventListener('pointerdown',e=>{
   if(e.button!==0||state.view!=='timeline')return;
   const target=e.target;
   if(!target.closest('.track-lane')||target.closest('.clip,.track-label,button,input,[draggable=true]'))return;
   reset();
   const point=coords(e),box=document.createElement('div');box.className='timeline-marquee';
   box.style.left=point.x+'px';box.style.top=point.y+'px';box.style.width='1px';box.style.height='1px';
   canvas.append(box);
   marquee={pointerId:e.pointerId,x:point.x,y:point.y,box,moved:false,
     startClientX:e.clientX,startClientY:e.clientY,additive:e.shiftKey||e.ctrlKey,
     base:new Set(state.selected)};
   scroller.classList.add('is-marquee-selecting');
   window.addEventListener('pointermove',move,true);
   window.addEventListener('pointerup',stop,true);
   window.addEventListener('pointercancel',stop,true);
   window.addEventListener('blur',stop,true);
 },true);
}
installTimelineMarquee();
let drag=null;
function onClipDown(e){if(e.button!==0)return;e.preventDefault();e.stopPropagation();const el=e.currentTarget,cid=el.dataset.cid,cl=state.data.clips.find(c=>c.id===cid);if(!cl)return;const target=e.target;let mode=target.dataset.mode|| (target.classList.contains('clip-gain')?'gain':'move');if(mode==='move'){if(e.shiftKey){state.selected.has(cid)?state.selected.delete(cid):state.selected.add(cid)}else if(!state.selected.has(cid))state.selected=new Set([cid]);state.activeTrack=cl.track_id}else{state.selected=new Set([cid]);state.activeTrack=cl.track_id}drag={mode,cid,cl:{...cl},x:e.clientX,y:e.clientY,selected:[...state.selected],original:state.data.clips.map(c=>({...c})),startRect:el.getBoundingClientRect(),changed:false};window.addEventListener('pointermove',moveClip);window.addEventListener('pointerup',endClip,{once:true});window.addEventListener('pointercancel',endClip,{once:true});$$('.clip').forEach(c=>c.classList.toggle('selected',state.selected.has(c.dataset.cid)))}
function moveClip(e){if(!drag)return;const z=state.zoom;let dx=(e.clientX-drag.x)/z;const dy=e.clientY-drag.y,original=drag.cl;let changes={};if(Math.abs(e.clientX-drag.x)>1||Math.abs(e.clientY-drag.y)>1)drag.changed=true;if(drag.mode==='move'){const min=Math.min(...drag.selected.map(id=>drag.original.find(c=>c.id===id)?.start||0));dx=Math.max(dx,-min);drag.selected.forEach(id=>{const c=state.data.clips.find(x=>x.id===id),base=drag.original.find(x=>x.id===id);if(c&&base)c.start=Math.max(0,base.start+dx)});const lanes=$$('.track-lane'),hit=lanes.find(l=>{const r=l.getBoundingClientRect();return e.clientY>=r.top&&e.clientY<r.bottom});if(hit&&drag.selected.length===1)state.data.clips.find(c=>c.id===drag.cid).track_id=hit.dataset.track;changes={start:state.data.clips.find(c=>c.id===drag.cid).start}}else if(drag.mode==='left'){const amount=clamp(dx,Math.max(-original.start,-original.offset/original.speed),original.duration-.05);changes={start:Math.max(0,original.start+amount),offset:Math.max(0,original.offset+amount*original.speed),duration:original.duration-amount}}else if(drag.mode==='right'){changes={duration:clamp(original.duration+dx,.05,Math.max(.05,(sourceDuration(original)-original.offset)/original.speed))}}else if(drag.mode==='stretch'){const srcLen=sourceDuration(original)-original.offset;const dur=clamp(original.duration+dx,Math.max(.1,original.duration*original.speed/2),original.duration*original.speed/.5);changes={speed:clamp(original.speed*original.duration/dur,.5,2),duration:Math.min(dur,srcLen/clamp(original.speed*original.duration/dur,.5,2))}}else if(drag.mode==='fadein'){changes={fade_in:clamp(original.fade_in+dx,0,original.duration)}}else if(drag.mode==='fadeout'){changes={fade_out:clamp(original.fade_out-dx,0,original.duration)}}else if(drag.mode==='gain'){changes={gain:clamp(Math.round((original.gain-dy*.2)*10)/10,-60,18)}};if(drag.mode!=='move'){Object.assign(state.data.clips.find(c=>c.id===drag.cid),changes)}const clip=state.data.clips.find(c=>c.id===drag.cid);
$('#clipInfo').textContent=`${drag.mode} · ${timeFmt(clip.start)} · ${clip.duration.toFixed(2)}s · ${clip.gain.toFixed(1)}dB · ${Math.round(clip.speed*100)}%`;
for(const id of drag.selected){const item=state.data.clips.find(c=>c.id===id),node=document.querySelector(`[data-cid="${id}"]`);if(item&&node){node.style.left=(125+item.start*state.zoom)+'px';node.style.width=Math.max(10,item.duration*state.zoom)+'px';node.querySelector('.clip-gain').style.top=clamp(27-item.gain*.75,13,44)+'px';node.querySelector('.fade-in-visual').style.width=item.fade_in*state.zoom+'px';node.querySelector('.fade-out-visual').style.width=item.fade_out*state.zoom+'px';}}
}
async function endClip(e){window.removeEventListener('pointermove',moveClip);window.removeEventListener('pointerup',endClip);window.removeEventListener('pointercancel',endClip);if(!drag)return;const data=drag;drag=null;const ids=data.mode==='move'?data.selected:[data.cid];const changes=[];for(const id of ids){const current=state.data.clips.find(c=>c.id===id),prev=data.original.find(c=>c.id===id);if(!current||!prev)continue;const diff={};for(const k of ['start','track_id','offset','duration','speed','gain','fade_in','fade_out'])if(current[k]!==prev[k])diff[k]=current[k];if(Object.keys(diff).length)changes.push({id,diff})}await guard(async()=>{if(changes.length){state.history.push(JSON.stringify(data.original));if(state.history.length>70)state.history.shift();state.future=[]}for(const u of changes)await send(`/clips/${u.id}`,u.diff,'PATCH');if(changes.length)notify(`${changes.length} clip aggiornate`);await reloadProject()})}
function openContext(e,entries){e.preventDefault();e.stopPropagation();const c=$('#contextMenu');c.hidden=false;c.innerHTML=entries.map((x,i)=>`<button data-menu="${i}">${esc(x.label)}</button>`).join('');c.style.left=Math.min(e.clientX,window.innerWidth-245)+'px';c.style.top=Math.min(e.clientY,window.innerHeight-300)+'px';$$('[data-menu]').forEach(el=>el.onclick=()=>{c.hidden=true;guard(entries[+el.dataset.menu].fn)})}
function openClipContext(e,cl){const line=activeLinesByTake()[cl.source_id]?.line;const alternatives=line?.takes.filter(t=>t.id!==cl.source_id)||[];const entries=[];
 if(line)entries.push({label:'🎙 Riregistra clip qui (nuova take)',fn:()=>rerecordClip(cl,line)});
 entries.push(...alternatives.map(t=>({label:`▶ ${t.name} ${t.preferred?'★':''} (${t.duration.toFixed(2)}s)`,fn:async()=>{const offset=Math.min(cl.offset,Math.max(0,t.duration-.05));const dur=Math.min(cl.duration,(t.duration-offset)/cl.speed);await replaceClipSource(cl.id,t.id,Math.max(.05,dur),offset)}})));
 if(!line)entries.push({label:'Solo le clip vocali possono essere riregistrate',fn:()=>{}});
 else if(!alternatives.length)entries.push({label:'Nessuna take alternativa',fn:()=>{}});
 openContext(e,entries)}
async function rerecordClip(cl,line){
 // This workflow uploads NOTHING until the user hears and confirms the take.
 if(!navigator.mediaDevices?.getUserMedia||typeof MediaRecorder==='undefined')throw Error('Per riregistrare occorre aprire l’app su localhost o HTTPS');
 const overlay=$('#modal'),body=$('#modalBody'),save=$('#modalConfirm'),cancel=$('#modalCancel');
 $('#modalTitle').textContent='Riregistra clip · '+line.character;
 body.innerHTML=`<p class="rerecord-phrase">${esc(line.text)}</p><div class="rerecord-controls"><button id="clipRecStart" type="button">● REC</button><button id="clipRecStop" type="button" disabled>■ STOP</button><span id="clipRecClock">00:00</span></div><audio id="clipRecPreview" controls preload="metadata" hidden></audio><p id="clipRecStatus" aria-live="polite">La take precedente rimane conservata. La clip mantiene posizione e traccia.</p>`;
 overlay.hidden=false;save.textContent='✓ Conferma e sostituisci clip';save.disabled=true;
 let recorder=null,stream=null,parts=[],blob=null,url=null,start=0,recordedDuration=0,clockTimer=null,recording=false,uploading=false;
 const status=$('#clipRecStatus'),clock=$('#clipRecClock'),beginBtn=$('#clipRecStart'),stopBtn=$('#clipRecStop'),preview=$('#clipRecPreview');
 const stopStream=()=>{if(stream){stream.getTracks().forEach(t=>t.stop());stream=null}if(clockTimer){clearInterval(clockTimer);clockTimer=null}};
 const cleanup=()=>{stopStream();if(url){URL.revokeObjectURL(url);url=null}save.disabled=false;save.textContent='Conferma';overlay.hidden=true;cancel.onclick=null;save.onclick=null};
 beginBtn.onclick=()=>guard(async()=>{
   if(recording||uploading)return;
   try{
     stream=await navigator.mediaDevices.getUserMedia({audio:true});
     const mime=['audio/webm;codecs=opus','audio/webm','audio/mp4'].find(t=>MediaRecorder.isTypeSupported(t));
     recorder=new MediaRecorder(stream,mime?{mimeType:mime}:{});parts=[];blob=null;
     if(url){URL.revokeObjectURL(url);url=null}
     preview.hidden=true;preview.removeAttribute('src');save.disabled=true;
     recorder.ondataavailable=e=>{if(e.data.size)parts.push(e.data)};
     recorder.onstop=()=>{recordedDuration=Math.max(.05,(performance.now()-start)/1000);stopStream();recording=false;stopBtn.disabled=true;beginBtn.disabled=false;beginBtn.textContent='↻ Registra ancora';
       blob=new Blob(parts,{type:recorder.mimeType||'audio/webm'});
       if(blob.size<256){blob=null;status.textContent='Registrazione troppo breve. Riprova.';return}
       url=URL.createObjectURL(blob);preview.src=url;preview.hidden=false;save.disabled=false;status.textContent='Ascolta la nuova take. Solo la conferma sostituirà questa clip.';
     };
     recorder.start();recording=true;start=performance.now();beginBtn.disabled=true;stopBtn.disabled=false;
     status.textContent='● Registrazione in corso';clockTimer=setInterval(()=>clock.textContent=timeFmt((performance.now()-start)/1000).slice(0,5),200);
   }catch(err){stopStream();recording=false;beginBtn.disabled=false;throw err}
 });
 stopBtn.onclick=()=>{if(recording&&recorder?.state==='recording')recorder.stop()};
 cancel.onclick=()=>{if(uploading)return;if(recorder?.state==='recording'){recorder.onstop=null;recorder.stop()}cleanup();notify('Nuova take scartata: clip originale invariata')};
 save.onclick=()=>guard(async()=>{
   if(recording||!blob||uploading)return;uploading=true;save.disabled=true;cancel.disabled=true;
   const fd=new FormData(),ext=blob.type.includes('mp4')?'m4a':'webm';
   fd.append('file',blob,'riregistrazione.'+ext);fd.append('duration_hint',String(recordedDuration));
   status.textContent='Salvataggio nuova take e sostituzione della clip...';
   try{const result=await api(`/clips/${cl.id}/rerecord`,{method:'POST',body:fd});
     cleanup();cancel.disabled=false;await reloadProject();notify('Nuova take registrata · clip sostituita; vecchia take conservata');
   }catch(err){uploading=false;save.disabled=false;cancel.disabled=false;status.textContent='Errore: '+err.message;throw err}
 });
}

async function replaceClipSource(cid,tid,dur,offset){checkpoint();await send(`/clips/${cid}/source`,{source_id:tid,duration:dur,offset},'PATCH');await reloadProject()}
function openEmptyContext(e,tr,t){const entries=[{label:`Inserisci suono a ${timeFmt(t)}`,fn:()=>chooseSound(tr,t)},{label:'Seleziona da qui — tutte (Alt+Y)',fn:async()=>selectForward('all',t)},{label:'Seleziona da qui — questa traccia (Ctrl+Alt+Y)',fn:async()=>{state.activeTrack=tr.id;selectForward('track',t)}}];openContext(e,entries)}
function chooseSound(tr,t){const sounds=state.data.sounds.filter(s=>s.kind===tr.kind);if(!sounds.length){notify('Nessun audio in questa categoria. Importalo in Libreria audio.',true);return}const html=`<p>Traccia: ${esc(tr.name)} · ${timeFmt(t)}</p><select id="pickSound" style="width:100%">${sounds.map(s=>`<option value="${s.id}">${esc(s.name)}</option>`).join('')}</select>`;modal('Inserisci file dalla libreria',html).then(async yes=>{if(!yes)return;await guard(async()=>{checkpoint();await send(`/projects/${state.pid}/clips`,{source_type:'sound',source_id:$('#pickSound').value,track_id:tr.id,start:t});await reloadProject()})})}
function selectForward(mode,t=state.playhead){const track=state.activeTrack;state.selected=new Set(state.data.clips.filter(c=>c.start+c.duration>=t-1e-6&&(mode==='all'||c.track_id===track)).map(c=>c.id));renderTimeline();notify(`${state.selected.size} clip selezionate`)}
async function splitSelected(ids){if(!state.pid)return;const selected=ids||[...state.selected];if(selected.some(cid=>state.data.clips.some(c=>c.id===cid&&state.playhead>c.start+.03&&state.playhead<c.start+c.duration-.03)))checkpoint();let done=0;for(const cid of selected){const c=state.data.clips.find(x=>x.id===cid);if(c&&state.playhead>c.start+.03&&state.playhead<c.start+c.duration-.03){await send(`/clips/${cid}/split`,{position:state.playhead});done++}}await reloadProject();notify(done?`${done} clip tagliate`:'Nessuna clip attraversa la testina')}
function isTrackAudible(tid){const tr=state.data?.tracks.find(t=>t.id===tid);if(!tr||tr.muted)return false;const anySolo=state.data.tracks.some(t=>t.solo);return !anySolo||!!tr.solo}
function syncTrackAudio(){for(const item of state.playAudios){if(!isTrackAudible(item.clip.track_id))item.audio.volume=0;else{const tr=state.data.tracks.find(t=>t.id===item.clip.track_id);item.base=Math.min(1,Math.pow(10,(item.clip.gain+(tr?.volume||0))/20));item.audio.volume=item.base}}}
function stopPlayback(){state.playing=false;state.playTimers.forEach(clearTimeout);state.playTimers=[];state.playAudios.forEach(obj=>{obj.audio.pause()});state.playAudios=[];if(state.playFrame)cancelAnimationFrame(state.playFrame);state.playFrame=null}
const clipAudioCache=new Map();
function timelineAudio(c){
 const uri=c.source_type==='take'?`/api/v2/takes/${c.source_id}/audio`:`/api/v2/sounds/${c.source_id}/audio`;
 // Reuse elements for metadata; clone for concurrent use of identical source.
 let item=clipAudioCache.get(uri);
 if(!item){item=new Audio();item.preload='auto';item.src=uri;clipAudioCache.set(uri,item);if(clipAudioCache.size>36){const first=clipAudioCache.keys().next().value;clipAudioCache.delete(first)}}
 return {audio:state.playAudios.some(x=>x.audio===item)?new Audio(uri):item,uri};
}
function preloadTimelineAudios(){
 if(!state.data)return;
 const clips=state.data.clips.filter(c=>c.start+c.duration>state.playhead).sort((a,b)=>a.start-b.start).slice(0,8);
 for(const c of clips){const path=c.source_type==='take'?`/api/v2/takes/${c.source_id}/audio`:`/api/v2/sounds/${c.source_id}/audio`;if(!clipAudioCache.has(path)){const a=new Audio(path);a.preload='metadata';clipAudioCache.set(path,a)}}
}
function playTimeline(){
 stopPlayback();
 if(!state.data?.clips.length){notify('La timeline non contiene clip.');return}
 const from=state.playhead,start=performance.now();state.playing=true;
 const candidates=state.data.clips.filter(c=>c.start+c.duration>from && isTrackAudible(c.track_id));
 for(const c of candidates){
  const delay=Math.max(0,(c.start-from)*1000);
  const begin=()=>{if(!state.playing)return;const {audio:a}=timelineAudio(c);const tr=state.data.tracks.find(t=>t.id===c.track_id);
   const skip=Math.max(0,from-c.start);const starting=c.offset+skip*c.speed;
   const entry={audio:a,clip:c,base:Math.min(1,Math.pow(10,(c.gain+(tr?.volume||0))/20))};state.playAudios.push(entry);
   a.preload='auto';a.playbackRate=c.speed;a.volume=entry.base;
   // Seeking before metadata is loaded is not dependable across browsers.
   const run=()=>{if(!state.playing)return;
     const elapsed=clamp(state.playhead-c.start,0,c.duration);
     if(elapsed>=c.duration)return;
     try{a.currentTime=c.offset+elapsed*c.speed}catch(e){}
     a.play().catch(err=>{if(state.playing)notify('Impossibile riprodurre '+clipName(c,activeLinesByTake())+': '+err.message,true)});
     state.playTimers.push(setTimeout(()=>a.pause(),Math.max(0,(c.duration-elapsed)*1000)+100));
   };
   if(a.readyState>=1)run();else a.addEventListener('loadedmetadata',run,{once:true});
   a.addEventListener('error',()=>{if(state.playing)notify('Audio non decodificabile in anteprima: controlla il formato.',true)},{once:true});
  };
  // Play the clip at time zero in the same user gesture; it avoids browser autoplay blocking.
  if(delay<5)begin();else state.playTimers.push(setTimeout(begin,delay));
 }
 const frame=()=>{if(!state.playing)return;state.playhead=from+(performance.now()-start)/1000;
  for(const obj of state.playAudios){const elapsed=state.playhead-obj.clip.start;const fi=obj.clip.fade_in>0?clamp(elapsed/obj.clip.fade_in,0,1):1;const fo=obj.clip.fade_out>0?clamp((obj.clip.duration-elapsed)/obj.clip.fade_out,0,1):1;obj.audio.volume=isTrackAudible(obj.clip.track_id)?clamp(obj.base*Math.min(fi,fo),0,1):0}
  drawPlayhead();if(state.playhead>Math.max(...state.data.clips.map(c=>c.start+c.duration))+1){stopPlayback();return}state.playFrame=requestAnimationFrame(frame)};frame();
}

async function download(path){
 const url='/api/v2'+path;notify('Esportazione in corso…');
 try{const response=await fetch(url);if(!response.ok){let detail=await response.json().catch(()=>({detail:'Errore '+response.status}));throw Error(detail.detail||'Esportazione non riuscita')}
 const blob=await response.blob();const type=path.endsWith('/wav')?'wav':path.endsWith('/mp3')?'mp3':'json';const href=URL.createObjectURL(blob);const a=document.createElement('a');a.href=href;a.download=`Maleduclasse_${state.pid}.${type}`;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(href),10000);notify(`Esportazione ${type.toUpperCase()} completata`)}catch(e){notify('Export: '+e.message,true)}
}
window.addEventListener('beforeunload',e=>{if(state.dirty){e.preventDefault();e.returnValue=''}});
document.addEventListener('pointerdown',e=>{if(!e.target.closest('#contextMenu'))$('#contextMenu').hidden=true;if(!e.target.closest('.syntax-wrapper')){const m=$('#mentionMenu');if(m){m.hidden=true;mentionDismissedAt=mentionContext()?.start}}});
document.addEventListener('keydown',e=>{
  if (state.pid && state.view==='script' && (e.ctrlKey || e.metaKey) && e.key.toLowerCase()==='f' && $('#modal').hidden) {
    e.preventDefault();
    openScriptSearch();
    return;
  }
  if(e.key==='Escape'){$('#contextMenu').hidden=true;if(state.view==='timeline')clearSelection();else stopPlayback();return}
  const editing=(['INPUT','TEXTAREA','SELECT'].includes(document.activeElement?.tagName)&&document.activeElement?.type!=='range')||document.activeElement?.isContentEditable;
  if(editing){if(e.ctrlKey&&e.key.toLowerCase()==='s'&&state.pid){e.preventDefault();guard(saveScript)}return}
  if(state.view==='timeline'&&state.pid){
    if((e.key==='Delete'||e.key==='Backspace')&&state.selected.size){e.preventDefault();guard(async()=>{checkpoint();const ids=[...state.selected];for(const id of ids)await api(`/clips/${id}`,{method:'DELETE'});state.selected.clear();await reloadProject();notify(`${ids.length} clip rimosse dalla timeline (file conservati)`)});return}

    if(e.ctrlKey&&e.key.toLowerCase()==='z'){e.preventDefault();guard(e.shiftKey?redoTimeline:undoTimeline);return}
    if(!e.ctrlKey&&!e.altKey&&!e.metaKey&&(e.key===','||e.key==='.'||e.code==='Comma'||e.code==='Period')&&state.selected.size){e.preventDefault();guard(async()=>{checkpoint();const dx=(e.key===','||e.code==='Comma'?-1:1)/state.frameRate;await send(`/projects/${state.pid}/clips/shift`,{ids:[...state.selected],delta:dx});await reloadProject()});return}
    if(e.altKey&&e.key.toLowerCase()==='y'){e.preventDefault();selectForward(e.ctrlKey?'track':'all');return}
    if(!e.altKey&&!e.ctrlKey&&!e.metaKey&&e.key.toLowerCase()==='s'){e.preventDefault();guard(()=>splitSelected());return}
    if(e.code==='Space'){e.preventDefault();state.playing?stopPlayback():playTimeline();return}
  }
});
$$('.tabs button').forEach(el=>el.onclick=()=>{if(!state.pid){notify('Crea prima un progetto',true);return}setView(el.dataset.view)});
$('#settingsCast').onclick=()=>{if(state.pid)setView('cast');else notify('Crea prima un progetto',true)};$('#newProject').onclick=()=>guard(newProject);$('#welcomeNew').onclick=()=>guard(newProject);
$('#scriptText').oninput=()=>{state.mentionIndex=0;mentionDismissedAt=null;onDraft()};$('#scriptText').onscroll=syncScriptScroll;
new ResizeObserver(positionScriptHighlight).observe($('#scriptText'));
$('#scriptText').onkeyup=e=>{if(!['ArrowDown','ArrowUp','Enter','Escape'].includes(e.key))showMentions()};$('#scriptText').addEventListener('keydown',e=>{const menu=$('#mentionMenu');if(menu.hidden)return;const items=mentionCandidates(mentionContext()?.term||'');if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();state.mentionIndex=(state.mentionIndex+(e.key==='ArrowDown'?1:-1)+items.length)%items.length;showMentions()}else if((e.key==='Enter'||e.key==='Tab')&&items.length){e.preventDefault();acceptMention(items[state.mentionIndex].id)}else if(e.key==='Escape'){e.stopPropagation();mentionDismissedAt=mentionContext()?.start;menu.hidden=true}});

let dictation=null;
$('#dictateScript').onclick=()=>{const Recognition=window.SpeechRecognition||window.webkitSpeechRecognition;if(!Recognition){notify('Dettatura non supportata dal browser attuale',true);return}if(dictation){dictation.stop();return}const rec=new Recognition();dictation=rec;rec.lang='it-IT';rec.interimResults=false;rec.continuous=true;$('#dictateScript').classList.add('listening');$('#dictateScript').setAttribute('aria-pressed','true');rec.onresult=e=>{let str='';for(let i=e.resultIndex;i<e.results.length;i++)if(e.results[i].isFinal)str+=e.results[i][0].transcript+' ';if(str)insertAtCursor(str)};rec.onerror=e=>notify('Dettatura: '+e.error,true);rec.onend=()=>{dictation=null;$('#dictateScript').classList.remove('listening');$('#dictateScript').setAttribute('aria-pressed','false')};try{rec.start()}catch(e){rec.onend();notify(e.message,true)}};
$('#saveScript').onclick=()=>guard(saveScript);
$('#toggleIssues').onclick=()=>{$('#issues').hidden=!$('#issues').hidden};
$$('[data-snippet]').forEach(el=>el.onclick=()=>insertAtCursor(`\n${el.dataset.snippet}`));
$('#insertCharacter').onclick=()=>{const items=charNames();if(!items.length){notify('Crea prima almeno un personaggio nella sezione Cast.',true);return}const html=`<select id="personPicker" style="width:100%">${items.map(c=>`<option value="${esc(c.name)}">${esc(c.name)}</option>`).join('')}</select>`;modal('Inserisci personaggio',html).then(yes=>{if(yes)insertCharacterTag(items.find(x=>x.name===$('#personPicker').value))})};

function insertCharacterTag(character){
  if(!character)return;
  const ta=$('#scriptText'),pos=ta.selectionStart;
  const prefix=pos>0&&ta.value[pos-1]!=='\n'?'\n':'';
  insertAtCursor(prefix+'@'+character.name+'\n');
  const key='maf-character-rank:'+state.pid;let ranks={};
  try{ranks=JSON.parse(localStorage.getItem(key)||'{}')}catch{}
  ranks[character.id]=(ranks[character.id]||0)+1;
  try{localStorage.setItem(key,JSON.stringify(ranks))}catch{}
  renderCharacterRail();
}
function renderCharacterRail(){
 const rail=$('#characterQuickRail');if(!rail||!state.pid)return;
 const key='maf-character-rank:'+state.pid;let ranks={};
 try{ranks=JSON.parse(localStorage.getItem(key)||'{}')}catch{}
 const chars=[...charNames()].sort((a,b)=>(ranks[b.id]||0)-(ranks[a.id]||0)||a.name.localeCompare(b.name,'it'));
 rail.innerHTML=chars.map(c=>`<button type="button" class="character-shortcut" data-quick-char="${c.id}" title="Inserisci @${esc(c.name)}"><span class="character-avatar">${c.avatar_url?`<img alt="" src="${esc(c.avatar_url)}">`:esc(c.name.slice(0,2).toUpperCase())}</span><span class="character-shortcut-name">${esc(c.name)}</span></button>`).join('')||'<p class="rail-empty">Aggiungi personaggi dal Cast</p>';
 rail.querySelectorAll('[data-quick-char]').forEach(btn=>btn.onclick=()=>insertCharacterTag(chars.find(c=>c.id===btn.dataset.quickChar)));
}
let sfxPreview=null;
async function openSfxPicker(){
  if(!state.pid)return;
  const sounds=(await api('/sounds')).filter(s=>s.kind==='sfx');
  if(!sounds.length){notify('Nessun effetto sonoro in Libreria audio.',true);return}
  const snapshot=$('#scriptText').selectionStart;
  const okPromise=modal('Inserisci effetto sonoro',`<p class="footnote">Cerca e ascolta senza uscire dal copione. Il tag scelto collega esattamente il suono della libreria.</p><input id="sfxSearch" placeholder="Cerca nome o tag…" style="width:100%;margin-bottom:12px"><div id="sfxResults" class="sfx-picker-list"></div>`);
  const box=$('#sfxResults'),query=$('#sfxSearch');let selected=null;
  const paint=()=>{
    const text=query.value.trim().toLocaleLowerCase('it');
    const filtered=sounds.filter(s=>soundMatches(s,text));
    box.innerHTML=filtered.map(s=>`<div class="sfx-picker-entry ${selected===s.id?'chosen':''}"><button data-sfx-select="${s.id}" type="button" title="Seleziona effetto"><b>${esc(s.name)}</b><small>${s.tag ? '/sfx '+esc(s.tag) : 'Senza tag'}</small></button><button type="button" data-sfx-preview="${s.id}" title="Anteprima">▶</button></div>`).join('')||'<p class="footnote">Nessun risultato.</p>';
    box.querySelectorAll('[data-sfx-select]').forEach(btn=>btn.onclick=()=>{selected=btn.dataset.sfxSelect;paint()});
    box.querySelectorAll('[data-sfx-preview]').forEach(btn=>btn.onclick=()=>{
      const soundId=btn.dataset.sfxPreview;
      if(sfxPreview?.datasetSoundId===soundId){
        if(sfxPreview.paused){sfxPreview.play().then(()=>{btn.textContent='Ⅱ'}).catch(()=>notify('Anteprima non disponibile',true))}
        else{sfxPreview.pause();btn.textContent='▶'}
        return;
      }
      if(sfxPreview){sfxPreview.pause();sfxPreview=null}
      box.querySelectorAll('[data-sfx-preview]').forEach(b=>b.textContent='▶');
      sfxPreview=new Audio(`/api/v2/sounds/${soundId}/audio`);
      sfxPreview.datasetSoundId=soundId;
      sfxPreview.onended=()=>{btn.textContent='▶'};
      sfxPreview.play().then(()=>{btn.textContent='Ⅱ'}).catch(()=>{btn.textContent='▶';notify('Anteprima non disponibile',true)});
    });
  };
  query.oninput=paint;paint();query.focus();
  const yes=await okPromise;
  if(sfxPreview){sfxPreview.pause();sfxPreview=null}
  if(!yes)return;
  const sound=sounds.find(s=>s.id===selected);
  if(!sound){notify('Seleziona prima un effetto sonoro.',true);return}
  if (!sound.tag) {
    const tag = window.prompt('Assegna un tag a ' + sound.name)?.trim();
    if (!tag) return;
    await api('/sounds/' + sound.id, {
      method: 'PATCH',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({tag}),
    });
    sound.tag = tag;
    const projectSound = state.data.sounds.find(item => item.id === sound.id);
    if (projectSound) projectSound.tag = tag;
  }
  const ta=$('#scriptText');ta.focus();ta.setSelectionRange(snapshot,snapshot);
  insertAtCursor((snapshot>0&&ta.value[snapshot-1]!=='\n'?'\n':'')+'/sfx '+sound.tag+'\n');
}
$('#insertSfx').onclick=()=>guard(openSfxPicker);

$('#importWord').onclick=()=>$('#wordInput').click();
$('#wordInput').onchange=()=>guard(async()=>{const file=$('#wordInput').files[0];if(!file)return;const fd=new FormData();fd.append('file',file);const r=await api(`/projects/${state.pid}/word`,{method:'POST',body:fd});if(state.dirty&&!await modal('Sostituire la bozza?','<p>Le modifiche non salvate verranno sostituite dal Word importato. Nessun dato archiviato sarà alterato fino a Salva.</p>'))return;$('#scriptText').value=r.text;onDraft();notify(`${r.paragraphs} paragrafi importati: verifica i blocchi e premi Salva`)});
$('#addActor').onclick=()=>guard(async()=>{let name=$('#actorName').value.trim();if(!name)return;await send('/actors',{name});$('#actorName').value='';await reloadProject()});
$('#addCharacter').onclick=()=>guard(async()=>{let name=$('#characterName').value.trim();if(!name)return;await send('/characters',{name,actor_id:$('#characterActor').value||null});$('#characterName').value='';await reloadProject()});
$('#actorFilter').onchange=renderRecording;$('#recordFilter').onchange=renderRecording;$('#recordSearch').oninput=renderRecording;
$('#soundSearch').oninput=renderSounds;
$('#uploadSound').onclick=()=>guard(async()=>{const f=$('#soundFile').files[0];if(!f)throw Error('Scegli un file audio');const fd=new FormData();fd.append('file',f);fd.append('kind',$('#soundKind').value);fd.append('tag',$('#soundTag').value.trim());await api('/sounds/upload',{method:'POST',body:fd});$('#soundTag').value='';$('#soundFile').value='';await reloadProject();notify('Suono importato')});
$('#scanSounds').onclick=()=>guard(async()=>{let path=$('#scanPath').value.trim();if(!path)throw Error('Inserisci percorso cartella');const r=await send('/sounds/scan',{path,kind:$('#soundKind').value});try{localStorage.setItem('maf-sound-folder',path)}catch{}await reloadProject();notify(`${r.indexed} file indicizzati`)});

$('#sendTimeline').onclick=()=>guard(async()=>{if(state.dirty)throw Error('Salva prima la sceneggiatura');const r=await send(`/projects/${state.pid}/assemble`,{});await reloadProject();notify('Timeline aggiornata · '+r.inserted+' nuove clip')});
$('#addTrack').onclick=()=>guard(async()=>{let kind='voice';const pending=modal('Nuova traccia',`<label for="trackKindPicker">Tipo di traccia</label><select id="trackKindPicker" style="width:100%"><option value="voice">Voce</option><option value="temp">Provvisoria</option><option value="sfx">SFX</option><option value="music">Musica</option><option value="ambient">Ambiente</option></select>`);$('#trackKindPicker').onchange=e=>kind=e.target.value;const ok=await pending;if(!ok)return;await send(`/projects/${state.pid}/tracks`,{kind});await reloadProject()});
// No zoom slider in v0.7; Alt+wheel remains the supported zoom control.
$('#timelineScroller').addEventListener('wheel',e=>{if(e.altKey){e.preventDefault();zoomAtPlayhead(state.zoom*(e.deltaY<0?1.12:1/1.12))}},{passive:false});
// Middle-mouse panning: drag empty background or any clip to scroll both axes.
// Capture-phase interception prevents the normal clip move/ruler scrub handlers
// from firing. Alt+wheel zoom and left-button editing are unchanged.
(function installMiddleMousePan(){
  const scroller=$('#timelineScroller');
  let pan=null;
  const stop=(e)=>{
    if(!pan)return;
    if(e&&e.pointerId!==undefined&&e.pointerId!==pan.pointerId)return;
    pan=null;
    scroller.classList.remove('is-middle-panning');
    window.removeEventListener('pointermove',move,true);
    window.removeEventListener('pointerup',stop,true);
    window.removeEventListener('pointercancel',stop,true);
    window.removeEventListener('blur',stop,true);
  };
  const move=(e)=>{
    if(!pan||e.pointerId!==pan.pointerId)return;
    // Some pointer devices stop reporting button state after a missed mouseup.
    if((e.buttons&4)===0){stop(e);return;}
    e.preventDefault();e.stopImmediatePropagation();
    scroller.scrollLeft=pan.scrollX-(e.clientX-pan.x);
    scroller.scrollTop=pan.scrollY-(e.clientY-pan.y);
  };
  scroller.addEventListener('pointerdown',e=>{
    if(e.button!==1)return;
    e.preventDefault();e.stopImmediatePropagation();
    stop();
    pan={pointerId:e.pointerId,x:e.clientX,y:e.clientY,
      scrollX:scroller.scrollLeft,scrollY:scroller.scrollTop};
    scroller.classList.add('is-middle-panning');
    window.addEventListener('pointermove',move,true);
    window.addEventListener('pointerup',stop,true);
    window.addEventListener('pointercancel',stop,true);
    window.addEventListener('blur',stop,true);
  },true);
  // Suppress browser auto-scroll wheel-click in the timeline only.
  scroller.addEventListener('auxclick',e=>{
    if(e.button===1){e.preventDefault();e.stopPropagation();}
  },true);
  scroller.addEventListener('mousedown',e=>{if(e.button===1)e.preventDefault()},true);
})();

$('#toggleTimelineLibrary').onclick=()=>{$('#timelineSoundBank').hidden=!$('#timelineSoundBank').hidden;renderTimelineSoundBank()};$('#timelineSoundSearch').oninput=renderTimelineSoundBank;

$('#exportWav').onclick=()=>{if(state.pid)download(`/projects/${state.pid}/export/wav`)};
$('#exportMp3').onclick=()=>{if(state.pid)download(`/projects/${state.pid}/export/mp3`)};
$('#exportJson').onclick=()=>{if(!state.pid)return;window.location.href=`/api/v2/projects/${state.pid}/export/aaf`};

async function bootstrap(){try{await projects();await api('/cast');const pref=await api('/preferences');if(pref.sound_folder)$('#scanPath').value=pref.sound_folder;$('#conn').innerHTML='<i></i> Server online'}catch(e){$('#conn').textContent='● Server offline';notify(e.message,true)}}
bootstrap();
try{$('#scanPath').value=localStorage.getItem('maf-sound-folder')||''}catch{}

// LAN sync observer: fetch only a tiny stamp and never replace an unsaved script.
setInterval(async()=>{
  if(state.dirty||document.hidden||mafSyncPollBusy)return;
  if(state.view==='script'&&document.activeElement===$('#scriptText'))return;
  mafSyncPollBusy=true;
  try{
    await projects(); // include episodes newly created on Android
    if(!state.pid)return;
    const stamp=await api(`/projects/${state.pid}/sync-stamp`);
    const value=JSON.stringify(stamp);
    if(mafSyncStamp&&mafSyncStamp!==value){
      await refresh();
      notify('Modifiche sincronizzate dalla rete locale');
    }
    mafSyncStamp=value;
  }catch(err){/* offline or server not ready: preserve the current editor */}
  finally{mafSyncPollBusy=false}
},12000);

async function copyScriptForWhatsapp() {
  const script = $('#scriptText').value;
  const formatted = script.split(/\r?\n/).map(line => {
    const text = line.trim();
    if (text.startsWith('@')) return '\n' + text.slice(1).trim().replace(/:$/, '') + ':';
    if (!text.startsWith('/')) return text;
    const body = text.slice(1).trim();
    const [command, ...words] = body.split(/\s+/);
    const kind = command.toLowerCase();
    const argument = words.join(' ');
    if (['scena', 'sfx', 'pausa', 'musica', 'ambiente'].includes(kind)) {
      return '\n' + kind.toUpperCase() + ': ' + argument + '\n';
    }
    return body ? '\n(' + (kind === 'azione' ? argument : body) + ')\n' : '';
  }).join('\n').replace(/\n{3,}/g, '\n\n').trim();
  try {
    await navigator.clipboard.writeText(formatted);
    notify('Sceneggiatura copiata');
  } catch {
    notify('Impossibile accedere agli appunti',true);
  }
}
$('#copyScript').onclick = copyScriptForWhatsapp;

$('#pairingSettings').onclick = () => guard(async () => {
  const request = async () => {
    const response = await fetch('/api/pairing', {cache: 'no-store'});
    if (!response.ok) throw Error('Impostazioni di sincronizzazione non disponibili');
    return await response.json();
  };
  const {url, key, synced_at} = await request();
  const open = modal('Sincronizzazione', `
    <p>Collega PC e Android alla stessa rete Wi-Fi privata.</p>
    <p>Su Android, apri Sincronizzazione e seleziona Collega PC / codice.</p>
    <p>Inserisci il codice e lascia vuoto l’indirizzo per rilevare il PC. Compilalo se il rilevamento non riesce.</p>
    <p>Indirizzo PC <code>${esc(url || 'Rete non rilevata')}</code></p>
    <p>Codice di abbinamento <code>${esc(key)}</code></p>
    <p id="pairingState"></p><p id="pairingTime"></p>`);
  const update = stamp => {
    const time = stamp ? new Date(stamp) : null;
    const active = time && Date.now() - time.getTime() < 45000;
    const status = $('#pairingState'), last = $('#pairingTime');
    if (!status || !last) return;
    status.textContent = !url ? 'Stato: rete non rilevata' :
      active ? 'Stato: sincronizzazione Android recente' : 'Stato: in attesa di Android';
    last.textContent = 'Ultima sincronizzazione: ' + (time ? time.toLocaleString('it-IT') : 'Mai registrata');
  };
  update(synced_at);
  const poll = setInterval(async () => {
    try { update((await request()).synced_at); } catch { /* Keep the last known state. */ }
  }, 4000);
  try { await open; } finally { clearInterval(poll); }
});

$('#exportScript').onclick = () => {
  const blob = new Blob([$('#scriptText').value], {type: 'text/plain;charset=utf-8'});
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'sceneggiatura.txt';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};
$('#importScript').onclick = () => $('#scriptFile').click();
$('#scriptFile').onchange = () => guard(async () => {
  const input = $('#scriptFile');
  const file = input.files[0];
  input.value = '';
  if (!file) return;
  if (file.size > 2000000) throw Error('Il file supera 2 MB');
  const script = new TextDecoder('utf-8', {fatal: true}).decode(await file.arrayBuffer());
  if (!await modal('Importa sceneggiatura', '<p>Il testo viene caricato nella bozza. Premi Salva copione per applicarlo.</p>')) return;
  $('#scriptText').value = script;
  onDraft();
});

$('#importCast').onclick = () => $('#castFile').click();
$('#castFile').onchange = () => guard(async () => {
  const input = $('#castFile');
  const file = input.files[0];
  input.value = '';
  if (!file) return;
  const body = new FormData();
  body.append('file', file);
  await api('/backup/cast', {method: 'POST', body});
  state.cast = await api('/cast');
  renderCast();
  renderCharacterRail();
  notify('Cast importato');
});

$('#importBackup').onclick = () => $('#backupFile').click();
$('#backupFile').onchange = () => guard(async () => {
  const input = $('#backupFile');
  const file = input.files[0];
  input.value = '';
  if (!file) return;
  if (!await modal('Importa backup', '<p>I progetti del backup vengono aggiunti come copie indipendenti.</p>')) return;
  const body = new FormData();
  body.append('file', file);
  const result = await api('/backup/full', {method: 'POST', body});
  await projects();
  notify(`Progetti importati: ${result.projects}`);
});

const SCRIPT_SEARCH_PAGE = 100;
let scriptMatches = [];
let shownScriptMatches = SCRIPT_SEARCH_PAGE;

function comparableScriptText(text) {
  return text.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '');
}

function findScriptLines(text, query) {
  const terms = comparableScriptText(query).trim().split(/\s+/).filter(Boolean);
  if (!terms.length) return [];
  let offset = 0;
  const matches = [];
  text.split('\n').forEach((raw, index) => {
    const start = offset;
    offset += raw.length + 1;
    const line = raw.trim();
    const folded = comparableScriptText(line);
    if (!terms.every(term => folded.includes(term))) return;
    const position = Math.max(0, folded.indexOf(terms[0]) - 48);
    const snippet = (position ? '…' : '') + line.slice(position, position + 150) +
      (line.length > position + 150 ? '…' : '');
    matches.push({row: index + 1, start, end: start + raw.length, snippet});
  });
  return matches;
}

function updateScriptSearch() {
  if ($('#scriptSearchPanel').hidden) return;
  const query = $('#scriptSearch').value.trim();
  scriptMatches = findScriptLines($('#scriptText').value, query);
  shownScriptMatches = SCRIPT_SEARCH_PAGE;
  $('#scriptSearchCount').textContent = query ?
    (scriptMatches.length ? `${scriptMatches.length} risultati` : 'Nessun risultato') :
    'Cerca una o più parole nella stessa riga.';
  renderScriptSearch();
}

function renderScriptSearch() {
  $('#scriptSearchResults').innerHTML = scriptMatches.slice(0, shownScriptMatches).map((match, index) =>
    `<li><button type="button" data-script-match="${index}">Riga ${match.row} · ${esc(match.snippet)}</button></li>`
  ).join('');
  $('#moreScriptResults').hidden = shownScriptMatches >= scriptMatches.length;
}

function openScriptSearch() {
  $('#scriptSearchPanel').hidden = false;
  $('#openScriptSearch').setAttribute('aria-expanded', 'true');
  updateScriptSearch();
  $('#scriptSearch').focus();
  $('#scriptSearch').select();
}

function closeScriptSearch() {
  $('#scriptSearchPanel').hidden = true;
  $('#openScriptSearch').setAttribute('aria-expanded', 'false');
  $('#scriptText').focus();
}

function goToScriptMatch(match) {
  const input = $('#scriptText');
  const colored = $('#scriptHighlight');
  const walker = document.createTreeWalker(colored, NodeFilter.SHOW_TEXT);
  let offset = match.start;
  let node = walker.nextNode();
  input.focus({preventScroll: true});
  input.setSelectionRange(match.start, match.end, 'backward');
  while (node && offset >= node.length) {
    offset -= node.length;
    node = walker.nextNode();
  }
  if (node) {
    const range = document.createRange();
    range.setStart(node, offset);
    range.setEnd(node, offset + 1);
    const position = range.getBoundingClientRect().top - colored.getBoundingClientRect().top;
    input.scrollTop = position - input.clientHeight / 3;
    syncScriptScroll();
  }
  input.scrollIntoView({block: 'nearest'});
}

$('#openScriptSearch').onclick = openScriptSearch;
$('#closeScriptSearch').onclick = closeScriptSearch;
$('#scriptSearch').oninput = updateScriptSearch;
$('#scriptSearchPanel').addEventListener('keydown', event => {
  if (event.key === 'Escape') {
    event.stopPropagation();
    closeScriptSearch();
  } else if (event.key === 'Enter' && event.target === $('#scriptSearch') && scriptMatches.length) {
    event.preventDefault();
    goToScriptMatch(scriptMatches[0]);
  }
});
$('#scriptSearchResults').onclick = event => {
  const match = event.target.closest('[data-script-match]');
  if (match) goToScriptMatch(scriptMatches[Number(match.dataset.scriptMatch)]);
};
$('#moreScriptResults').onclick = () => {
  const firstNew = shownScriptMatches;
  shownScriptMatches += SCRIPT_SEARCH_PAGE;
  renderScriptSearch();
  $('#scriptSearchResults').querySelector(`[data-script-match="${firstNew}"]`)?.focus();
};
