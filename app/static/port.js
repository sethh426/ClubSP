"use strict";
let desk;
const el = id => document.getElementById(id);
const money = n => n == null ? "—" : new Intl.NumberFormat("en-US",{style:"currency",currency:"USD",maximumFractionDigits:2}).format(n);
function node(tag, value, cls) { const n=document.createElement(tag); if(value != null)n.textContent=String(value); if(cls)n.className=cls; return n; }
function status(message) { el("status").textContent=message; }
async function api(path, body) {
  const options={cache:"no-store",credentials:"same-origin"};
  if(body!==undefined){options.method="POST";options.headers={"Content-Type":"application/json"};options.body=JSON.stringify(body);}
  const response=await fetch(path,options);
  if(response.status===401){location.href="/login";throw Error("Owner authentication required");}
  const result=await response.json(); if(!response.ok)throw Error(result.error||"Request failed");return result;
}
function empty(target, text){target.replaceChildren(node("p",text,"empty"));}
function table(target, columns, rows, message="No records yet."){
  if(!rows.length){empty(target,message);return;}
  const wrap=node("div",null,"table-wrap"),t=node("table"),head=node("thead"),tr=node("tr");
  columns.forEach(c=>tr.append(node("th",c)));head.append(tr);t.append(head);const body=node("tbody");
  rows.forEach(row=>{const r=node("tr");row.forEach(v=>r.append(node("td",v??"—")));body.append(r);}); t.append(body);wrap.append(t);target.replaceChildren(wrap);
}
function bars(target, rows, message){
  if(!rows.length){empty(target,message);return;}
  const max=Math.max(...rows.map(x=>x.amount_usd),1);
  target.replaceChildren(...rows.map(x=>{
    const row=node("div",null,"bar-row"),info=node("div",x.label);
    info.append(node("small",x.detail));const m=node("meter");m.min=0;m.max=max;m.value=x.amount_usd;m.setAttribute("aria-label",x.label+" "+money(x.amount_usd));row.append(info,m,node("strong",money(x.amount_usd)));return row;
  }));
}
function choices(select, list, label){
  const old=select.value;select.replaceChildren(new Option(label,""),...list.map(x=>new Option(x.label,x.value)));
  if(list.some(x=>x.value===old))select.value=old;
}
function renderMarket(){
  const m=desk.market.markets.find(x=>x.name===el("market").value);
  if(!m){empty(el("price-groups"),"Select a market with recorded property or qualified land demand.");empty(el("prices"),"No parcel-specific price evidence.");empty(el("budgets"),"No qualified land acquisition criteria.");return;}
  el("price-groups").replaceChildren(...m.price_groups.map(g=>{
    const box=node("div",null,"group");box.append(node("span",g.group.replaceAll("_"," ")+" · "+g.kind.replaceAll("_"," ")),node("strong",money(g.median_usd)),node("span",g.count?g.count+" observation(s) · "+money(g.min_usd)+" – "+money(g.max_usd):"No evidence recorded"));return box;
  }));
  bars(el("prices"),m.prices.map(x=>({...x,label:x.buyer+" · "+x.address,detail:x.group.replaceAll("_"," ")+" / "+x.kind.replaceAll("_"," ")+" / "+x.observed_on+" / "+x.evidence_reference})),"No recent recorded price for a specific parcel in this market.");
  bars(el("budgets"),m.budgets.map(x=>({...x,label:x.buyer,detail:"Budget ceiling · "+x.verified_at.slice(0,10)+" · "+x.evidence_reference})),"No current owner-qualified land acquisition budgets in this market.");
}
function updateEvents(){
  const f=el("price-form"),buyer=desk.market.buyers.find(b=>b.id===f.elements.relationship_id.value);
  choices(f.elements.event_id,(buyer?.events||[]).map(e=>({value:e.id,label:e.occurred_on+" · "+e.evidence_reference})),"Select incoming source");
}
async function action(button, fn){button.disabled=true;try{await fn();}catch(e){status(e.message);}finally{button.disabled=false;}}
function updateOutreach(){
  const f=el("outreach-form"),r=desk.delivery_recipients.find(x=>x.id===f.elements.recipient.value);
  choices(f.elements.market,(r?.markets||[]).map(m=>({value:m,label:m})),"Select buyer market");
  choices(f.elements.contact_id,desk.seller_contacts.filter(c=>r&&c.email===r.email&&c.permission_status==="permitted"&&["owner","representative"].includes(c.role)).map(c=>({value:c.id,label:c.name+" · "+c.role_reference})),"Select verified-by-owner contact");
  f.elements.market.required=f.elements.purpose.value==="buyer";
  f.elements.contact_id.required=f.elements.purpose.value==="seller";
}
function render(){
  const o=desk.overview;
  el("updated").textContent="Snapshot generated "+new Date(o.generated_at).toLocaleString()+" · recorded data, not automatically verified";
  el("metrics").replaceChildren(...Object.entries(o.counts).map(([key,v])=>{const c=node("div",null,"metric");c.append(node("span",key.replaceAll("_"," ")),node("strong",v));return c;}));
  choices(el("market"),desk.market.markets.map(x=>({value:x.name,label:x.name})),"Select market");if(!el("market").value&&desk.market.markets.length)el("market").value=desk.market.markets[0].name;renderMarket();
  const f=el("price-form");choices(f.elements.property_id,desk.market.properties.map(p=>({value:p.id,label:[p.address,p.city,p.state].join(", ")})),"Select property");
  choices(f.elements.relationship_id,desk.market.buyers.map(b=>({value:b.id,label:[b.name,b.company].filter(Boolean).join(" · ")})),"Select buyer");updateEvents();
  el("sources").replaceChildren(...(desk.discovery.sources||[]).map(s=>{
    const card=node("article"),b=node("button","Check source now"); b.type="button";
    b.addEventListener("click",()=>action(b,async()=>{status("Checking "+s.name+"…");const r=await api("/api/discovery/check",{source_id:s.source_id});await load();status(s.name+": "+r.status+" · "+(r.candidates||[]).length+" candidates");}));
    card.append(node("h4",s.name),node("p",(s.status||"not_checked").replaceAll("_"," ")+" · "+(s.candidates||[]).length+" candidate(s)"),node("p",s.fetched_at?"Last check "+s.fetched_at.slice(0,16).replace("T"," ")+" UTC"+(s.stale?" · stale":""):"No live check recorded","muted"),b);return card;
  }));
  const parcel=desk.parcel_run;
  if(!parcel)empty(el("parcel-results"),"No parcel search recorded.");
  else {
    const box=node("div"),desc=node("p",parcel.subdivision+" · "+parcel.status+" · "+parcel.retrieved_at+(parcel.truncated?" · limited results":""));
    const listing=node("div");table(listing,["Parcel ID","Address / owner of record","Classification / acres","Prior recorded sale"],(parcel.parcels||[]).map(r=>[r.PP_PIN,[r.SITE_ADDR,r.OWNER_NAME].filter(Boolean).join(" · "),[r.DOR_DESC,r.LAND_ACRES==null?null:r.LAND_ACRES+" acres"].filter(Boolean).join(" · "),r.SALE_YEAR&&r.SALE_PRICE?[r.SALE_YEAR,money(r.SALE_PRICE)].join(" · "):"Not reported"]),parcel.message||"No eligible vacant parcels returned.");box.append(desc,listing);el("parcel-results").replaceChildren(box);
  }
  const providers=desk.provider_integrations.providers||[],queue=desk.provider_integrations.search_queue||[];
  const p=node("div");p.append(node("h3","Licensed property provider searches"),node("p",providers.length?providers.map(x=>x.name+": "+(x.configured?"configured; "+x.remaining_local_requests+" remaining local requests":"not configured")).join(" · "):"No provider configured","muted"));
  queue.filter(x=>x.provider_id&&x.search_intent_ids?.length).forEach(q=>{
    const i=desk.search_intents.find(x=>x.intent_id===q.search_intent_ids[0]);if(!i)return;
    const row=node("div",null,"bar-row"),b=node("button","Run search");b.type="button";row.append(node("span",i.market),node("span",q.provider_id+" · "+q.action),b);
    b.onclick=()=>action(b,async()=>{if(!confirm("This provider request may use paid quota. Run it now?"))return;status("Searching "+i.market+"…");await api("/api/providers/search",{provider_id:q.provider_id,search_intent_id:i.intent_id,confirm_paid_request:true});await load();status("Search completed. Review staged candidates.");});p.append(row);
  });el("provider").replaceChildren(p);
  table(el("candidates"),["Property / source","Status"],desk.candidate_rows.slice(0,100).map(r=>[r.address||r.source_url||r.id,r.status]),"No staged candidate rows. Check a source or import licensed property data.");
  const email=o.email;el("email").replaceChildren(node("p",(email.expected_email||"Gmail mailbox not configured")+" · "+(email.connected?"connected":"not connected")+" · "+(email.sending_enabled?"reviewed send enabled":"sending disabled")+" · No autonomous delivery","empty"));
  table(el("contact-list"),["Name / company","Email","Source","Permission / queue"],desk.market.contact_book.map(r=>[[r.name,r.company].filter(Boolean).join(" · "),r.email,r.source_reference,r.permission+" · "+r.queue_status]),"No buyer or partner contacts. Add sourced records in the relationship desk.");
  table(el("seller-list"),["Seller","Email","Permission"],desk.seller_contacts.map(c=>[c.name||c.full_name||c.id,c.email,c.permission||c.permission_status]),"No property-linked seller contacts.");
  table(el("deals"),["Address","Market","Strategy","Stage"],desk.deals.map(d=>[d.address,d.city+", "+d.state,d.strategy,d.stage]),"No recorded deals.");
  choices(el("outreach-form").elements.recipient,desk.delivery_recipients.filter(r=>!r.draft_id).map(r=>({value:r.id,label:r.name+" · "+r.email})),"Select reviewed recipient");updateOutreach();
  const c=el("contract-form");choices(c.elements.document,desk.contracts.map(d=>({value:d.id,label:d.address+" · "+d.kind+" · "+d.version})),"Select reviewed contract");
  choices(c.elements.recipient,desk.delivery_recipients.map(r=>({value:r.id,label:r.name+" · "+r.email})),"Select reviewed recipient");
}
async function load(){desk=await api("/api/port/desk");render();}
el("parcel-form").onsubmit=e=>{e.preventDefault();const f=e.target;action(f.querySelector("button"),async()=>{status("Querying official county parcel records…");const r=await api("/api/port/parcels",{subdivision:f.elements.subdivision.value});await load();status("County query: "+r.status+" · "+r.parcels.length+" parcel records");});};
el("market").onchange=renderMarket;el("price-form").elements.relationship_id.onchange=updateEvents;
el("price-form").elements.kind.onchange=e=>{const a=el("price-form").elements.amount;a.disabled=e.target.value==="withdrawn";a.required=!a.disabled;};
el("refresh").onclick=()=>action(el("refresh"),async()=>{await load();status("Workspace refreshed.");});
el("price-form").onsubmit=e=>{e.preventDefault();const f=e.target;action(f.querySelector("button"),async()=>{const d=Object.fromEntries(new FormData(f));delete d.confirmed;d.owner_confirmed_exact_price=f.elements.confirmed.checked;d.request_key=crypto.randomUUID();await api("/api/port/prices",d);f.reset();f.elements.amount.disabled=false;f.elements.amount.required=true;await load();status("Source-backed observation saved.");});};
el("outreach-form").elements.recipient.onchange=updateOutreach;
el("outreach-form").elements.purpose.onchange=updateOutreach;
el("outreach-form").onsubmit=e=>{e.preventDefault();const f=e.target;action(f.querySelector("button"),async()=>{const r=desk.delivery_recipients.find(x=>x.id===f.elements.recipient.value);if(!r)return;const values=Object.fromEntries(new FormData(f));await api("/api/relationships/"+encodeURIComponent(r.id)+"/drafts",{request_key:crypto.randomUUID(),profile_id:r.profile_id,event_id:r.event_id,port_outreach:{purpose:values.purpose,market:values.market,contact_id:values.contact_id,business_postal_address:values.business_postal_address,owner_confirmed_source_and_address:f.elements.confirmed.checked}});f.reset();await load();status("Targeted outreach draft prepared. Review and send separately in the relationship desk.");});};
el("contract-form").onsubmit=e=>{e.preventDefault();const f=e.target;action(f.querySelector("button"),async()=>{const recipient=desk.delivery_recipients.find(r=>r.id===f.elements.recipient.value);if(!recipient)return;await api("/api/relationships/"+encodeURIComponent(recipient.id)+"/drafts",{request_key:crypto.randomUUID(),profile_id:recipient.profile_id,event_id:recipient.event_id,draft_id:recipient.draft_id,contract_document_id:f.elements.document.value,owner_confirmed_recipient_and_secure_link:f.elements.confirmed.checked});f.reset();await load();status("Delivery draft prepared. Open relationship desk to review and explicitly send.");});};
el("logout").onclick=()=>action(el("logout"),async()=>{await api("/api/auth/logout",{});location.href="/login";});
load().catch(e=>status(e.message));
