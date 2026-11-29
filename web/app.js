import {DAY,money,num,escapeHTML as e,safeURL,state,recent,drop,meetsCriteria,filterVehicles,calculate} from './model.mjs';
const $ = id => document.getElementById(id);
let db, tab='shortlist';
const selected = new Set();
const statusText = {fresh:'Freshly retrieved',stale:'Historical · stale',unverified:'Unverified',removed:'Listing removed'};
const cpoText = {vw_advertised:'VW CPO advertised',dealer_advertised:'Dealer certified',unknown:'CPO unverified'};
const date = t => t ? new Date(t).toLocaleString(undefined,{month:'short',day:'numeric',year:'numeric',hour:'numeric',minute:'2-digit',timeZoneName:'short'}) : 'Never verified';
const shortDate = t => t ? new Date(t).toLocaleDateString(undefined,{month:'short',day:'numeric'}) : '—';
const age = t => t ? Math.max(0,Math.floor((Date.now()-Date.parse(t))/DAY)) : null;
const tag = (text,kind='neutral') => `<span class="badge ${kind}">${e(text)}</span>`;
const sTag = v => tag(statusText[state(v)],state(v)==='fresh'?'good':state(v)==='stale'?'warning':'neutral');
const link = (url,label,classes='') => `<a class="${classes}" href="${e(safeURL(url))}" target="_blank" rel="noopener noreferrer">${e(label)}</a>`;
function stored(key, fallback=null) { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } }
function save(key,value) { try { localStorage.setItem(key,JSON.stringify(value)); return true; } catch { return false; } }

async function load() {
  $('reload').disabled=true;
  try {
    const response=await fetch(`data/vehicles.json?t=${Date.now()}`,{cache:'no-store'});
    if (!response.ok) throw new Error(`Data request returned HTTP ${response.status}`);
    const data=await response.json();
    if (data.schema_version !== 1 || !data.vehicles || !data.sources) throw new Error('Unsupported data format');
    db=data;
    $('load-error').hidden=true;
    renderSummary();render();renderSources();
  } catch(err) {
    $('load-error').textContent=`Could not load monitoring data: ${err.message}. ${db?'The previous snapshot remains visible.':'No live prices are available. Please try again or check the GitHub workflow.'}`;
    $('load-error').hidden=false;
    if (!db) {$('result-count').textContent='Data unavailable';$('coverage-text').textContent='Coverage cannot be verified until monitoring data loads.';$('vehicle-grid').innerHTML='<div class="empty"><h3>Waiting for verified data</h3><p>We’ll show vehicles when a valid database is available.</p></div>';}
  } finally { $('reload').disabled=false; }
}
function renderSummary() {
  const vehicles=Object.values(db.vehicles);
  $('stat-matches').textContent=vehicles.filter(v=>meetsCriteria(v)&&state(v)==='fresh').length;
  $('stat-drops').textContent=vehicles.filter(v=>v.eligibility!=='excluded'&&drop(v)).length;
  $('stat-sync').textContent=date(db.last_success_at);
  $('sync-detail').textContent=`Last attempt: ${date(db.last_attempt_at)}`;
  $('coverage-text').textContent=`Partial nationwide coverage · ${db.coverage?.healthy_sources ?? 0} sources returning VINs · ${db.coverage?.proven_discovery_sources ?? 0} proven inventory feeds · ${(db.coverage?.states||[]).length} states reached. ${db.coverage?.limitation || 'Not all US dealerships are monitored.'}`;
  $('tab-count').textContent=vehicles.filter(v=>['match','priority'].includes(v.eligibility)&& (v.priority||v.status!=='removed')).length;
}
function filters() {return {tab,search:$('search').value,trim:$('trim').value,sort:$('sort').value,cpo:$('cpo').value,interior:$('interior').value,status:$('status').value,maxPrice:$('max-price').value,maxMiles:$('max-miles').value,newOnly:$('new-only').checked,dropsOnly:$('drops-only').checked};}
function render() {
  if(!db)return;
  const results=filterVehicles(Object.values(db.vehicles),filters());
  $('result-count').textContent=`${results.length} vehicle${results.length===1?'':'s'} · sorted by ${$('sort').selectedOptions[0].textContent.toLowerCase()}`;
  $('vehicle-grid').innerHTML=results.length?results.map(card).join(''):'<div class="empty"><h3>No vehicles in this view</h3><p>Try broader filters or check All records for unverified and historical listings.</p></div>';
  updateCompare();
}
function card(v) {
  const d=drop(v), fresh=state(v)==='fresh';
  return `<article class="vehicle-card" aria-label="${e(v.year||'Unverified')} Arteon ${e(v.vin)}">
  <div class="card-top">${v.priority?tag('★ Priority watch','priority'):recent(v)?tag('Newly discovered','good'):tag(v.eligibility==='match'?'Criteria match':'Tracked record')}<label class="checkbox"><input type="checkbox" data-compare="${e(v.vin)}" ${selected.has(v.vin)?'checked':''}>Compare</label></div>
  <div class="card-content"><h3 class="vehicle-title">${e(v.year||'Year unverified')} Volkswagen Arteon</h3><p class="trim-name">${e(v.trim||'Trim unverified')}</p><div class="price-row"><strong class="price">${money(v.price)}</strong>${d?`<span class="delta">−${money(-d.change)}</span>`:''}</div><p class="price-note">${fresh?'Advertised price':v.price!=null?'Last observed price · confirm with dealer':'No verified price retrieved'}</p>
  <dl class="spec-grid"><div><dt>Mileage</dt><dd>${num(v.mileage)}${v.mileage!=null?' mi':''}</dd></div><div><dt>Drivetrain</dt><dd>${e(v.drivetrain||'Unknown')}</dd></div><div><dt>Exterior</dt><dd>${e(v.exterior||'Unknown')}</dd></div><div><dt>Interior</dt><dd>${e(v.interior||'Unknown')}${v.light_interior?' · Light':''}</dd></div></dl>
  <div class="card-tags">${sTag(v)}${tag(cpoText[v.cpo]||'CPO unverified',v.cpo==='vw_advertised'?'good':'neutral')}${v.price_conflict?tag('Source price conflict','warning'):''}${(v.service_flags?.length||v.user_notes?.length)?tag('Review history notes','warning'):''}</div><p class="dealer-line">${e(v.dealer||'Dealer unknown')}<span>${e(v.location||'Location unverified')} · ${v.first_seen_at!=null?`${age(v.first_seen_at)} days tracked`:'Awaiting first observation'}</span></p>
  <div class="card-actions"><button class="button" data-detail="${e(v.vin)}">Details & history</button>${v.listing_url?link(v.listing_url,'Dealer listing','button secondary'):''}</div><div class="card-meta"><span class="vin">${e(v.vin)}</span><br>Observed ${e(date(v.snapshot_at))}</div>${v.eligibility==='excluded'?`<p class="fineprint">${e(v.eligibility_reason)}</p>`:''}</div></article>`;
}
function updateCompare() { $('compare').textContent=`Compare (${selected.size}/3)`; $('compare').disabled=selected.size<2;document.querySelectorAll('[data-compare]').forEach(el=>el.disabled=selected.size>=3&&!selected.has(el.dataset.compare)); }
function graph(v) {
  const history=v.price_history||[];
  if(!history.length)return '<div class="graph"><p class="muted">No price observations yet. A history will appear after successful retrieval.</p></div>';
  const groups=Object.groupBy(history,p=>p.source_url);
  return Object.entries(groups).map(([url,points])=>{
    const latest=points.at(-1);
    if(points.length===1)return `<div class="graph"><p><strong>${money(latest.price)}</strong> <span class="muted small">· First observed ${e(date(latest.at))}</span></p><p class="legend">One observation. No price trend can be inferred.</p>${link(url,'Observation source','text-link')}</div>`;
    const min=Math.min(...points.map(p=>p.price)),max=Math.max(...points.map(p=>p.price)),start=Date.parse(points[0].at),end=Date.parse(latest.at);
    const x=p=>55+((Date.parse(p.at)-start)/Math.max(1,end-start))*610,y=p=>130-((p.price-min)/Math.max(1,max-min))*90;
    const coords=points.map((p,i)=>`${i?`${x(p)},${y(points[i-1])} `:''}${x(p)},${y(p)}`).join(' ');
    return `<div class="graph"><svg viewBox="0 0 720 170" role="img" aria-label="Observed price changes from ${money(points[0].price)} to ${money(latest.price)}. Exact observations in the table below."><line x1="55" x2="665" y1="130" y2="130"/><text x="4" y="33">${money(max)}</text><text x="4" y="135">${money(min)}</text><polyline points="${coords}"/>${points.map(p=>`<circle cx="${x(p)}" cy="${y(p)}" r="4"/>`).join('')}<text x="55" y="160">${e(shortDate(points[0].at))}</text><text x="665" y="160" text-anchor="end">${e(shortDate(latest.at))}</text></svg><p class="legend">Observed changes only; lines do not establish availability between checks. ${link(url,'Source')}</p></div>`;
  }).join('');
}
function detail(vin) {
  const v=db.vehicles[vin];if(!v)return;
  const valuation=stored(`arteon-kbb-${vin}`,{});
  $('detail-content').innerHTML=`<p class="eyebrow">VEHICLE DOSSIER</p><h2 id="detail-title">${e(v.year||'Unverified year')} Arteon ${e(v.trim||'')}</h2><p class="vin">VIN ${e(v.vin)}</p><div class="detail-head"><div>${sTag(v)} ${v.priority?tag('Priority watch','priority'):''}<p class="small muted">${e(v.eligibility_reason)}</p></div><div><strong class="price">${money(v.price)}</strong><p class="small muted">${state(v)==='fresh'?'Advertised':'Last observed'} price</p></div></div>
  <dl class="detail-grid">${[['Dealer',v.dealer],['Location',v.location],['Mileage',v.mileage!=null?`${num(v.mileage)} mi`:'Unknown'],['Drivetrain',v.drivetrain],['Exterior',v.exterior],['Interior',v.interior],['CPO',cpoText[v.cpo]],['Days on market',v.reported_days_on_market??'Unknown'],['Days tracked',v.first_seen_at?`${age(v.first_seen_at)} · lower bound only`:'Unknown'],['First seen',date(v.first_seen_at)],['Snapshot retrieved',date(v.snapshot_at)],['Last attempt',date(v.last_attempt_at)]].map(([k,value])=>`<div><dt>${e(k)}</dt><dd>${e(value??'Unknown')}</dd></div>`).join('')}</dl>
  <div class="card-actions">${v.listing_url?link(v.listing_url,'Open original listing','button'):''}${v.price!=null?`<button class="button secondary" data-calculate="${e(v.vin)}">Use in Texas calculator</button>`:''}</div>
  <h3>Price history</h3>${v.price_conflict?'<p class="notice">Sources disagree on price. Review the individual observations before relying on the displayed asking price.</p>':''}${graph(v)}<details><summary class="small">View every recorded price</summary><div class="table-scroll history-table"><table><thead><tr><th>Observed</th><th>Price</th><th>Change</th><th>Source</th></tr></thead><tbody>${(v.price_history||[]).map(p=>`<tr><td>${e(date(p.at))}</td><td>${money(p.price)}</td><td>${p.change==null?'First observation':`${p.change<0?'−':'+'}${money(Math.abs(p.change))}`}</td><td>${link(p.source_url,p.source_id)}</td></tr>`).join('')||'<tr><td colspan="4">No observations</td></tr>'}</tbody></table></div></details>
  <h3>Certification & warranty</h3><p class="small">${e(v.cpo_evidence||'No vehicle-specific certification evidence retrieved')}.</p><p class="small muted">${e(v.warranty||'Unknown; obtain written VIN-specific coverage')}.</p>
  <h3>Maintenance & service review</h3><p class="small">${e(v.maintenance_status||'No verified service report retrieved')}. A clean-CARFAX claim does not establish maintenance quality.</p>${(v.service_flags||[]).map(f=>`<p class="notice">${e(f.label)} · ${e(f.basis)}</p>`).join('')}${(v.user_notes||[]).map(n=>`<p class="notice">${e(n)}</p>`).join('')}<p class="small muted">Request the full repair invoices and a pre-purchase inspection. No issues shown here does not mean no issues exist. Generic model reviews are excluded from service analysis.</p>
  <h3>Source evidence</h3><div class="table-scroll"><table><thead><tr><th>Listing source</th><th>Check result</th><th>Observed</th><th>Price</th><th>Facts in this snapshot</th></tr></thead><tbody>${Object.values(v.observations||{}).map(o=>`<tr><td>${link(o.listing_url,o.source_id)}</td><td>${e(o.fetch_status)}${o.error?`<br>${e(o.error)}`:''}</td><td>${e(date(o.observed_at))}</td><td>${money(o.price)}</td><td>${e(cpoText[o.cpo]||'CPO unknown')}<br>${e(o.drivetrain||'Drivetrain unknown')}<br>${e(o.interior||'Interior unknown')}</td></tr>`).join('')}</tbody></table></div><p class="fineprint">${e(v.price_basis||'No price evidence yet')}. Data is a dated dealer claim, not an independent verification of condition or sale availability.</p>
  <h3>Your KBB reference</h3><p class="small muted">${link('https://www.kbb.com/volkswagen/arteon/','Look up a valuation on KBB')}, then optionally save the amount and date here. Stored only in this browser; never uploaded or mixed into dealer price history.</p><form id="kbb-form" class="kbb-form" data-vin="${e(v.vin)}"><label>Your reference value<input name="value" type="number" min="1" max="150000" required value="${e(valuation.value||'')}" placeholder="USD"></label><label>Valuation date<input name="date" type="date" required max="${new Date().toISOString().slice(0,10)}" value="${e(valuation.date||'')}"></label><button type="submit" class="button secondary">Save privately</button><button type="button" id="clear-kbb" class="button secondary">Clear</button></form><p id="kbb-note" class="kbb-note" aria-live="polite">${valuation.value?`Manual reference: ${money(Number(valuation.value))} · ${e(valuation.date)} · not independently verified`:''}</p>`;
  $('kbb-form').addEventListener('submit',event=>{event.preventDefault();const f=new FormData(event.target),value=Number(f.get('value')),d=f.get('date');if(!Number.isFinite(value)||value<=0||d>new Date().toISOString().slice(0,10))return;const ok=save(`arteon-kbb-${vin}`,{value,date:d});$('kbb-note').textContent=ok?`Manual reference: ${money(value)} · ${d} · saved only in this browser`:'Browser storage unavailable; value was not saved.';});
  $('clear-kbb').addEventListener('click',()=>{save(`arteon-kbb-${vin}`,null);$('kbb-form').reset();$('kbb-form').elements.value.value='';$('kbb-form').elements.date.value='';$('kbb-note').textContent='Reference cleared.';});
  $('detail-dialog').showModal();
}
function compare() {
  const vehicles=[...selected].map(v=>db.vehicles[v]).filter(Boolean);
  const rows=[['Asking / last observed price',v=>money(v.price)],['Retrieval status',v=>statusText[state(v)]],['Mileage',v=>v.mileage!=null?`${num(v.mileage)} mi`:'Unknown'],['Trim',v=>v.trim],['Drivetrain',v=>v.drivetrain],['Interior',v=>v.interior],['Exterior',v=>v.exterior],['Certification',v=>cpoText[v.cpo]||'Unknown'],['Warranty',v=>v.warranty],['Dealer',v=>v.dealer],['Location',v=>v.location],['Days tracked (not market time)',v=>v.first_seen_at?age(v.first_seen_at):'Unknown'],['VIN',v=>v.vin],['Observed',v=>date(v.snapshot_at)],['Service history',v=>v.maintenance_status||'Unknown'],['Notes',v=>[...(v.user_notes||[]),...(v.service_flags||[]).map(f=>f.label)].join('; ')||'No verified issues recorded; history unknown']];
  $('compare-content').innerHTML=`<table><thead><tr><th>Vehicle</th>${vehicles.map(v=>`<th>${e(v.year||'Unknown year')} Arteon<br>${e(v.dealer)}</th>`).join('')}</tr></thead><tbody>${rows.map(([name,fn])=>`<tr><td>${e(name)}</td>${vehicles.map(v=>`<td>${e(fn(v)??'Unknown')}</td>`).join('')}</tr>`).join('')}<tr><td>Original listing</td>${vehicles.map(v=>`<td>${v.listing_url?link(v.listing_url,'View listing'):'Unverified'}</td>`).join('')}</tr></tbody></table>`;
  $('compare-dialog').showModal();
}
function renderSources() {
  $('source-table').innerHTML=Object.values(db.sources).map(s=>`<tr><td>${link(s.url,s.name)}<small>${e(s.scope||'Reference source')}</small></td><td>${tag(s.status,s.status==='success'?'good':s.status==='disabled'?'neutral':'warning')}</td><td>${s.unique_vins ?? '—'}<small>${s.kind==='listing'?'Fixed listing':`${s.discovery_vins ?? 0} found through inventory`} · ${s.new_vins ?? 0} new</small></td><td>${e(date(s.last_success_at))}</td><td>${e(s.reliability?.assessment?.replaceAll('_',' ')||'Not assessed')}<small>${s.reliability?.scheduled_hours_observed ?? 0}/24 scheduled hours observed · ${s.reliability?.successful_hours ?? 0} successful</small></td><td class="health-errors">${s.errors?.length?s.errors.map(err=>e(typeof err==='string'?err:err.reason)).join('<br>'):'No retrieval errors recorded.'}</td></tr>`).join('');
}
const calcIds=['budget','purchase','addons','trade','doc','registration','transport'];
function calc() {
  const values=Object.fromEntries(calcIds.map(id=>[id,$(id).value]));const c=calculate(values);
  $('tax-result').textContent=money(c.tax);$('fees-result').textContent=money(c.fees);$('otd-result').textContent=money(c.total);$('budget-result').textContent=`${money(Math.abs(c.remaining))} ${c.remaining>=0?'under':'over'} your budget`;$('budget-result').classList.toggle('over',c.remaining<0);$('trade-result').textContent=Number(values.trade)>0?`Estimated balance after trade allowance: ${money(c.balance)} (before any trade loan payoff).`:'';$('asking-limit').textContent=money(Math.floor(c.maxPrice));save('arteon-calculator',values);
}
const calculatorStored=stored('arteon-calculator',{});calcIds.forEach(id=>{if(Number.isFinite(Number(calculatorStored[id]))&&Number(calculatorStored[id])>=0)$(id).value=calculatorStored[id];$(id).addEventListener('input',calc);});calc();
['search','trim','sort','cpo','interior','status','max-price','max-miles','new-only','drops-only'].forEach(id=>$(id).addEventListener('input',render));
document.querySelectorAll('[data-tab]').forEach(el=>el.addEventListener('click',()=>{tab=el.dataset.tab;document.querySelectorAll('[data-tab]').forEach(b=>{b.classList.toggle('active',b===el);b.setAttribute('aria-pressed',String(b===el));});render();}));
document.addEventListener('click',event=>{const details=event.target.closest('[data-detail]');if(details)detail(details.dataset.detail);const c=event.target.closest('[data-calculate]');if(c){$('purchase').value=db.vehicles[c.dataset.calculate].price;calc();$('detail-dialog').close();$('calculator-heading').scrollIntoView({behavior:'smooth',block:'center'});$('purchase').focus({preventScroll:true});}});
$('vehicle-grid').addEventListener('change',event=>{const el=event.target;if(!el.dataset.compare)return;if(el.checked&&selected.size<3)selected.add(el.dataset.compare);else selected.delete(el.dataset.compare);updateCompare();});
document.querySelectorAll('.dialog-close').forEach(el=>el.addEventListener('click',()=>el.closest('dialog').close()));
document.querySelectorAll('dialog').forEach(el=>el.addEventListener('click',event=>{if(event.target===el){const r=el.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)el.close();}}));
$('reload').addEventListener('click',load);$('compare').addEventListener('click',compare);
await load();
// Expire freshness even if the dashboard remains open overnight.
setInterval(()=>{if(db){renderSummary();render();}},60000);
