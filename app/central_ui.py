"""Local administration UI. Serve only over trusted HTTPS or loopback."""
from fastapi.responses import HTMLResponse, Response

HTML = """<!doctype html><html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SmartTerminal-Zentrale</title><link rel="stylesheet" href="/admin/style.css">
<script src="/admin/ui.js" defer></script></head><body>
<header><h1>SmartTerminal-Zentrale</h1><p>Version 1.9.0-dev</p></header>
<main><form id="login"><label>Administrator-Zugangsschlüssel <input id="token" type="password" required autocomplete="off"></label> <button>Anmelden</button></form>
<p id="status" role="status"></p><section id="dashboard" hidden>
<button id="logout">Abmelden</button> <button id="refresh">Aktualisieren</button>
<h2>Dashboard</h2><p id="counts"></p>
<h2>Terminalverwaltung</h2><form id="terminal"><input name="name" required maxlength="120" placeholder="Terminalname"><button>Terminal registrieren</button></form>
<p id="newtoken"></p><div id="terminals"></div>
<h2>NFC-Kartenverwaltung</h2><form id="card"><input name="name" required maxlength="120" placeholder="Kartenname"><input name="first" required maxlength="64" placeholder="Erste UID"><input name="second" required maxlength="64" placeholder="Zweite UID"><button>Karte registrieren</button></form><div id="cards"></div>
<h2>Offene Kartenregistrierungen</h2><div id="enrollment"></div><h2>Ereignisprotokoll</h2><div id="audit"></div>
</section></main></body></html>"""

CSS = """body{font:16px system-ui,sans-serif;margin:0;background:#f4f6f8;color:#182435}header{background:#20354b;color:white;padding:20px}main{max-width:1000px;margin:auto;padding:20px}h2{border-bottom:1px solid #ccd3da;padding-bottom:8px}input,button{font:inherit;padding:9px;margin:4px;border:1px solid #aab5bf;border-radius:5px}button{cursor:pointer;background:#e6edf4}table{width:100%;border-collapse:collapse;background:white}td,th{text-align:left;padding:10px;border-bottom:1px solid #ddd}#newtoken{overflow-wrap:anywhere}"""

JS = """'use strict';
let token = '';
const el = id => document.getElementById(id);
async function api(path, method='GET', body) {
 const response = await fetch('/api/admin/'+path,{method,headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body),cache:'no-store'});
 if(!response.ok){const error=await response.json().catch(()=>({}));throw Error(typeof error.detail==='string'?error.detail:'Anfrage fehlgeschlagen: '+response.status);}
 return response.json();
}
function table(id, rows, columns, actions) {
 const t=document.createElement('table'), head=t.insertRow();
 for(const key of columns){const th=document.createElement('th');th.textContent=({id:'ID',name:'Name',enabled:'Freigabe',connection:'Verbindung',last_seen:'Letzter Kontakt (UTC)',uid_suffix:'UID-Endung',personal_no:'Personalnummer',terminal:'Terminal',created_at:'Zeitpunkt (UTC)',action:'Ereignis',target:'Ziel-ID'})[key]||key;head.append(th);}
 if(actions){const th=document.createElement('th');th.textContent='Aktion';head.append(th);}
 for(const row of rows){
  const tr=t.insertRow();
  for(const key of columns)tr.insertCell().textContent=key==='enabled'?(row[key]?'Aktiv':'Gesperrt'):String(row[key]??'');
  if(actions){const b=document.createElement('button');b.textContent=row.enabled?'Sperren':'Aktivieren';b.onclick=()=>run(async()=>{await api(id+'/'+row.id,'PATCH',{enabled:!row.enabled});await refresh();});tr.insertCell().append(b);}
 }
 el(id).replaceChildren(t);
}
async function refresh(){
 const [cards,terminals,audit,pending]=await Promise.all([api('cards'),api('terminals'),api('audit'),api('enrollment')]);
 el('counts').textContent=cards.length+' Karten / '+terminals.length+' Terminals';
 table('cards',cards,['id','name','uid_suffix','personal_no','enabled'],true);
 const cardRows=el('cards').querySelectorAll('tr');
 cards.forEach((row,i)=>{
  const b=document.createElement('button');b.textContent='Personalnummer';
  b.onclick=()=>{const value=prompt('OpenClockwork-Personalnummer (leer = Zuordnung entfernen)',row.personal_no??'');if(value===null)return;run(async()=>{await api('cards/'+row.id+'/assignment','PUT',{personal_no:value.trim()||null});await refresh();});};
  cardRows[i+1].lastElementChild.append(b);
 });
 table('terminals',terminals,['id','name','enabled','connection','last_seen'],true);
 const terminalRows=el('terminals').querySelectorAll('tr');
 terminals.forEach((row,i)=>{
  const cell=terminalRows[i+1].lastElementChild;
  const rename=document.createElement('button');rename.textContent='Umbenennen';
  rename.onclick=()=>{const name=prompt('Neuer Terminalname',row.name);if(name===null||!name.trim())return;run(async()=>{await api('terminals/'+row.id+'/name','PUT',{name:name.trim()});await refresh();});};
  const rotate=document.createElement('button');rotate.textContent='Schlüssel erneuern';
  rotate.onclick=()=>{if(!confirm('Der bisherige Schlüssel wird sofort ungültig. Fortfahren?'))return;run(async()=>{const result=await api('terminals/'+row.id+'/rotate','POST');el('newtoken').textContent='Einmaliger Zugangsschlüssel für '+row.name+': '+result.token;await refresh();});};
  cell.append(rename,rotate);
  if(!row.enabled){
   const remove=document.createElement('button');remove.textContent='Löschen';
   remove.onclick=()=>{if(confirm('Gesperrtes Terminal '+row.name+' endgültig löschen?'))run(async()=>{await api('terminals/'+row.id,'DELETE');await refresh();});};
   cell.append(remove);
  }
 });
 table('enrollment',pending,['id','name','uid_suffix','terminal','created_at'],false);
 const rows=el('enrollment').querySelectorAll('tr');
 pending.forEach((row,i)=>{
  const cell=rows[i+1].insertCell();
  for(const [decision,label] of [['approve','Freigeben'],['reject','Ablehnen']]){
   const b=document.createElement('button');b.textContent=label;
   b.onclick=()=>{if(confirm(label+' – '+row.name+'?'))run(async()=>{await api('enrollment/'+row.id+'/'+decision,'POST');await refresh();});};
   cell.append(b);
  }
 });
 table('audit',audit,['created_at','action','target'],false);
}
let busy=false;
async function run(fn){if(busy)return;busy=true;try{await fn();el('status').textContent='Bereit';}catch(e){el('status').textContent=e.message;}finally{busy=false;}}
setInterval(()=>{if(token&&!busy&&!el('dashboard').hidden&&!document.hidden)run(refresh);},15000);
el('login').onsubmit=e=>{e.preventDefault();run(async()=>{token=el('token').value;el('token').value='';try{await refresh();}catch(e){token='';throw e;}el('dashboard').hidden=false;el('login').hidden=true;});};
el('logout').onclick=()=>{if(busy)return;token='';el('dashboard').hidden=true;el('login').hidden=false;for(const id of ['cards','terminals','audit','enrollment','newtoken','counts'])el(id).replaceChildren();};
el('refresh').onclick=()=>run(refresh);
el('terminal').onsubmit=e=>{e.preventDefault();run(async()=>{const result=await api('terminals','POST',Object.fromEntries(new FormData(e.target)));el('newtoken').textContent='Einmaliger Zugangsschlüssel: '+result.token;e.target.reset();await refresh();});};
el('card').onsubmit=e=>{e.preventDefault();run(async()=>{await api('cards','POST',Object.fromEntries(new FormData(e.target)));e.target.reset();await refresh();});};
"""

def install_ui(app):
    @app.get("/admin", response_class=HTMLResponse)
    def admin_page():
        return HTMLResponse(HTML, headers={"Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'", "Referrer-Policy":"no-referrer"})

    @app.get("/admin/style.css")
    def admin_css():
        return Response(CSS, media_type="text/css")

    @app.get("/admin/ui.js")
    def admin_js():
        return Response(JS, media_type="application/javascript")
