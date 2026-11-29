export const DAY = 86400000;
export const FRESH_HOURS = 3;
export const money = n => Number.isFinite(n) ? new Intl.NumberFormat('en-US', {style:'currency',currency:'USD',maximumFractionDigits:0}).format(n) : 'Unknown';
export const num = n => Number.isFinite(n) ? n.toLocaleString('en-US') : 'Unknown';
export const escapeHTML = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export function safeURL(value) { try { const u = new URL(value); return u.protocol === 'https:' && !u.username && !u.password ? u.href : '#'; } catch { return '#'; } }
export function state(v, time = Date.now()) {
  if (v.status === 'removed') return 'removed';
  if (!v.snapshot_at) return 'unverified';
  if (v.status === 'stale' || time - Date.parse(v.snapshot_at) > FRESH_HOURS * 3600000) return 'stale';
  return v.status === 'available' ? 'fresh' : 'unverified';
}
export function recent(v, time = Date.now()) { const d = time - Date.parse(v.first_seen_at); return d >= 0 && d <= 7 * DAY; }
export function drop(v, time = Date.now()) {
  const changes = (v.price_history || []).filter(p => p.change < 0 && time - Date.parse(p.at) >= 0 && time - Date.parse(p.at) <= 7 * DAY);
  return changes.length ? changes.reduce((a,b) => Date.parse(a.at) > Date.parse(b.at) ? a : b) : null;
}
export function meetsCriteria(v) {
  if (!['priority','match'].includes(v.eligibility) || ![2022,2023].includes(v.year) || v.drivetrain !== '4Motion / AWD' || !Number.isFinite(v.price) || !Number.isFinite(v.mileage)) return false;
  return v.trim === 'SEL Premium R-Line' ? v.price <= 38000 && v.mileage <= 50000 : v.trim === 'SEL R-Line' && v.price <= 25000 && v.mileage <= 40000;
}
export function filterVehicles(vehicles, f, time = Date.now()) {
  const filtered = vehicles.filter(v => {
    if (f.tab === 'shortlist' && !['match','priority'].includes(v.eligibility)) return false;
    if (f.tab === 'shortlist' && v.status === 'removed' && !v.priority) return false;
    if (f.tab === 'priority' && !v.priority) return false;
    if (f.tab === 'excluded' && v.eligibility !== 'excluded') return false;
    if (f.tab !== 'excluded' && v.eligibility === 'excluded') return false;
    if (f.search && ![v.vin,v.dealer,v.location,v.interior,v.exterior,v.trim,v.year].join(' ').toLowerCase().includes(f.search.toLowerCase())) return false;
    if (f.trim && v.trim !== f.trim || f.cpo && v.cpo !== f.cpo || f.interior === 'light' && !v.light_interior || f.status && state(v,time) !== f.status) return false;
    if (!v.priority && f.maxPrice !== '' && f.maxPrice != null && (!Number.isFinite(v.price) || v.price > Number(f.maxPrice))) return false;
    if (!v.priority && f.maxMiles !== '' && f.maxMiles != null && (!Number.isFinite(v.mileage) || v.mileage > Number(f.maxMiles))) return false;
    if (f.newOnly && !recent(v,time) || f.dropsOnly && !drop(v,time)) return false;
    return true;
  });
  const score = v => (v.priority ? 1000 : 0) + (state(v,time) === 'fresh' ? 100 : 0) + (v.cpo === 'vw_advertised' ? 30 : 0) + (v.light_interior ? 20 : 0);
  return filtered.sort((a,b) => {
    if (f.sort === 'price') return (a.price ?? Infinity) - (b.price ?? Infinity);
    if (f.sort === 'mileage') return (a.mileage ?? Infinity) - (b.mileage ?? Infinity);
    if (f.sort === 'newest') return (Date.parse(b.first_seen_at) || 0) - (Date.parse(a.first_seen_at) || 0);
    if (f.sort === 'drop') return (drop(a,time)?.change ?? 0) - (drop(b,time)?.change ?? 0);
    return score(b) - score(a) || (a.price ?? Infinity) - (b.price ?? Infinity);
  });
}
export function calculate(input) {
  const n = k => Math.max(0, Number(input[k]) || 0);
  const price=n('purchase'), addons=n('addons'), trade=n('trade'), fees=n('doc')+n('registration')+n('transport');
  const tax = Math.round(Math.max(0,price+addons-trade)*0.0625*100)/100;
  const total = Math.round((price+addons+fees+tax)*100)/100;
  const budget=n('budget'), beforeTax=budget-fees;
  const maxPrice = Math.max(0, (beforeTax <= trade ? beforeTax : (beforeTax+trade*.0625)/1.0625)-addons);
  return {tax,fees,total,balance:Math.max(0,total-trade),remaining:budget-total,maxPrice};
}
