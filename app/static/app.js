const app = document.getElementById('app');
const homeBtn = document.getElementById('home');
homeBtn.onclick = () => { location.hash = ''; };

// Build DOM with textContent only: OCR text and merchant names are untrusted.
function h(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') e.className = v;
    else if (k.startsWith('on')) e[k] = v;
    else if (v !== false && v != null) e.setAttribute(k, v === true ? '' : v);
  }
  for (const k of kids.flat()) e.append(k instanceof Node ? k : document.createTextNode(k ?? ''));
  return e;
}
const money = (n, c) => `${(+n).toFixed(2)} ${c}`;
const api = async (path, opts) => {
  const r = await fetch(path, opts);
  if (!r.ok) {
    let m = r.statusText;
    try { const j = await r.json(); m = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail); } catch {}
    throw new Error(m);
  }
  return r.json();
};
// The countries on a trip: the main one plus any others, each with its own currency.
const tripCountries = t => [{ country: t.country, currency: t.currency }, ...(t.extra_countries || [])];
const curOf = (t, name) => (tripCountries(t).find(c => c.country === name) || tripCountries(t)[0]).currency;
const field = (label, input) => h('div', {}, h('label', {}, label), input);
const inp = (name, type = 'text', val = '', extra = {}) => h('input', { name, type, value: val, ...extra });

let flash = '';
async function listView() {
  homeBtn.hidden = true;
  const trips = await api('/api/trips');
  const msg = flash; flash = '';
  app.replaceChildren(
    msg ? h('div', { class: 'card' }, msg) : '',
    h('button', { onclick: () => { location.hash = '#new'; } }, 'New trip'),
    ...trips.map(t => h('a', { class: 't', href: `#trip/${t.id}` }, h('div', { class: 'card' },
      h('b', {}, t.name), h('div', { class: 'mute' },
        `${t.type} · ${t.country} · ${t.start.slice(0, 10)} to ${t.end.slice(0, 10)}`),
      h('div', { class: 'mute' }, t.submitted_at ? `Submitted. Receipts go ${t.purge_on}` : 'Not submitted')))),
    trips.length ? '' : h('p', { class: 'mute' }, 'No trips yet.'),
    jspCheck());
}

function jspCheck() {
  const box = h('div', { class: 'card' });
  const show = j => {
    const when = j.checked_at ? `Last checked ${j.checked_at.slice(0, 10)}, automatically every month.` : 'Not checked yet; it checks itself monthly.';
    box.replaceChildren(
      j.newer ? h('div', { class: 'warn' }, `JSP 752 has been updated (${j.latest}). These rules were checked against the ${j.reviewed} version. Read what changed before you claim.`)
        : h('div', { class: 'mute' }, j.latest ? `JSP 752 is up to date (gov.uk latest ${j.latest}).` : 'JSP 752 version not checked yet.'),
      ...(j.newer ? j.notes.map(n => h('div', { class: 'mute' }, `${n.date}: ${n.note}`)) : []),
      h('div', { class: 'mute' }, when),
      h('div', { class: 'row' },
        h('button', { class: 'sec', onclick: async () => {
          box.append(' Checking...');
          try { show(await api('/api/jsp-check', { method: 'POST' })); } catch (e) { box.append(` ${e.message}`); }
        } }, 'Check now'),
        j.newer ? h('button', { class: 'sec', onclick: async () => {
          if (confirm('Only press this once you have read the new JSP 752 and updated the rules if needed.')) show(await api('/api/jsp-check/reviewed', { method: 'POST' }));
        } }, 'I have reviewed it') : '',
        h('a', { href: j.url, target: '_blank', rel: 'noopener' }, h('button', { class: 'sec', style: 'width:100%' }, 'JSP 752 on gov.uk'))));
  };
  api('/api/jsp-check').then(show).catch(() => {});
  return box;
}

function datalists() {
  const codes = [...new Set(Object.values(COUNTRIES))].sort();
  return h('div', { hidden: true },
    h('datalist', { id: 'countries' }, Object.keys(COUNTRIES).map(c => h('option', { value: c }))),
    h('datalist', { id: 'currencies' }, codes.map(c => h('option', { value: c }, CURRENCY_NAMES[c] || ''))));
}

function newTripView(ex) {      // ex = an existing trip being edited
  homeBtn.hidden = false;
  const f = h('form', { class: 'card' },
    h('b', {}, ex ? 'Edit trip' : 'New trip'),
    field('Trip name', inp('name', 'text', ex?.name || '', { required: true, maxlength: 80 })),
    field('Type', h('select', { name: 'type' },
      h('option', { value: 'day' }, 'Day trip'), h('option', { value: 'detached' }, 'Detached duty'),
      h('option', { value: 'exercise' }, 'Exercise'))),
    field('Country (type to search)', inp('country', 'text', ex ? (canonCountry(ex.country) || ex.country) : 'United Kingdom', { required: true, list: 'countries', autocomplete: 'off' })),
    h('input', { name: 'currency', type: 'hidden', value: 'GBP' }),
    h('div', { class: 'mute', id: 'curnote' }),
    h('div', { id: 'curpick', hidden: true }, field('Currency (type to search)',
      inp('curtext', 'text', '', { list: 'currencies', maxlength: 3, autocomplete: 'off', style: 'text-transform:uppercase' }))),
    datalists(),
    field('Daily cap (from your unit, in the receipt currency)', inp('daily_cap', 'number', ex?.daily_cap ?? '30', { step: '0.01', min: '0.01', required: true })),
    h('b', {}, 'Other countries on this trip'),
    h('div', { class: 'mute' }, 'Add a country if you buy meals there too (e.g. a meal at Heathrow before flying out). Each gets its own cap from your unit.'),
    h('div', { id: 'extras' }),
    h('div', { class: 'row' }, h('button', { type: 'button', class: 'sec', onclick: () => addExtra({}) }, 'Add another country')),
    h('div', { class: 'two' },
      field('Left', inp('start', 'date', (ex?.start || '').slice(0, 10), { required: true })),
      field('Back', inp('end', 'date', (ex?.end || '').slice(0, 10), { required: true }))),
    field('Yardstick rate: 1 GBP = how many local units? (from xe.com, overseas FIA check only, optional)', inp('fx_rate', 'number', ex?.fx_rate || '', { step: '0.0001', min: '0' })),
    field('Receiving FIA?', h('select', { name: 'fia' }, h('option', { value: '0' }, 'No'), h('option', { value: '1' }, 'Yes'))),
    field('PAR nights (stayed with friends/family)', inp('par_nights', 'number', ex?.par_nights ?? '0', { min: '0' })),
    h('div', { class: 'row' }, h('button', { type: 'submit' }, ex ? 'Save changes' : 'Create trip'),
      ex ? h('button', { type: 'button', class: 'sec', onclick: () => { location.hash = `#trip/${ex.id}`; } }, 'Cancel') : ''),
    h('p', { class: 'mute' }, 'UK day cap is 30.00 GBP. Overseas and exercise caps come from your unit.'));
  const extrasBox = f.querySelector('#extras'), extraRows = [];
  const addExtra = x => {
    const row = {
      country: inp('xcountry', 'text', x.country || '', { list: 'countries', autocomplete: 'off', placeholder: 'Country' }),
      cap: inp('xcap', 'number', x.daily_cap ?? '', { step: '0.01', min: '0.01' }),
      rate: inp('xrate', 'number', x.fx_rate || '', { step: '0.0001', min: '0' }),
    };
    row.el = h('div', { class: 'item' }, row.country,
      field('Daily cap for this country (in its own currency)', row.cap),
      field('£1 = how many of its currency (leave blank if it is GBP)', row.rate),
      h('div', { class: 'irow' },
        h('button', { type: 'button', class: 'del', onclick: () => { extraRows.splice(extraRows.indexOf(row), 1); row.el.remove(); } }, 'x')));
    extraRows.push(row); extrasBox.append(row.el);
  };
  for (const x of (ex?.extra_countries || [])) addExtra(x);
  const note = f.querySelector('#curnote'), pick = f.querySelector('#curpick');
  const setCur = c => {
    f.currency.value = c;
    note.replaceChildren(`Currency: ${c}${CURRENCY_NAMES[c] ? ' (' + CURRENCY_NAMES[c] + ')' : ''}, from the country. `,
      h('a', { href: '#', onclick: e => { e.preventDefault(); pick.hidden = !pick.hidden; } }, 'Different on your receipts?'));
  };
  setCur(ex?.currency || 'GBP');
  if (ex) { f.type.value = ex.type; f.fia.value = ex.fia ? '1' : '0'; }
  f.country.onchange = () => {                       // the country decides the currency
    const c = COUNTRIES[canonCountry(f.country.value)];
    if (c) { setCur(c); f.curtext.value = ''; }
  };
  f.curtext.onchange = () => {
    const c = f.curtext.value.trim().toUpperCase();
    if (/^[A-Z]{3}$/.test(c)) setCur(c);
  };
  f.onsubmit = async e => {
    e.preventDefault();
    const country = canonCountry(f.country.value);
    if (!country) { alert('Pick a country from the list'); return; }
    f.country.value = country;
    const d = Object.fromEntries(new FormData(f));
    delete d.curtext; for (const k of ['xcountry', 'xcap', 'xrate']) delete d[k];
    d.daily_cap = +d.daily_cap; d.fx_rate = +d.fx_rate || 0;
    d.par_nights = +d.par_nights; d.fia = d.fia === '1';
    d.extra_countries = [];
    for (const r of extraRows) {
      const name = canonCountry(r.country.value);
      if (!name) { alert('Pick each extra country from the list'); return; }
      const currency = COUNTRIES[name], cap = +r.cap.value, rate = +r.rate.value || 0;
      if (!(cap > 0)) { alert(`Enter the daily cap for ${name}`); return; }
      if (currency !== 'GBP' && !rate) { alert(`Enter the rate for ${name} (1 GBP = how many ${currency}). Needed to combine a day with meals in two countries.`); return; }
      d.extra_countries.push({ country: name, currency, daily_cap: cap, fx_rate: rate });
    }
    if (d.extra_countries.length && d.currency !== 'GBP' && !d.fx_rate) { alert(`Enter the rate for ${d.country} too (1 GBP = how many ${d.currency}).`); return; }
    try { const r = await api(ex ? `/api/trips/${ex.id}` : '/api/trips', { method: ex ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(d) });
      location.hash = `#trip/${ex ? ex.id : r.id}`; } catch (x) { alert(x.message); }
  };
  app.replaceChildren(f);
}

async function tripView(id) {
  homeBtn.hidden = false;
  const { trip: t, receipts, summary: s } = await api(`/api/trips/${id}`);
  const cur = t.currency;
  const readReceipt = async input => {              // shared by the camera and the file picker
    const file = input.files[0];
    input.value = '';                                // so picking the same file again still fires
    if (!file) return;
    const fd = new FormData(); fd.append('file', file);
    app.prepend(h('p', { class: 'mute', id: 'busy' }, 'Reading receipt (a photo takes a few seconds)...'));
    try { receiptForm(t, await api(`/api/scan?trip_id=${t.id}`, { method: 'POST', body: fd })); }
    catch (x) { alert(x.message); document.getElementById('busy')?.remove(); }
  };
  const cameraInput = h('input', { type: 'file', accept: 'image/*', capture: 'environment', hidden: true });
  const uploadInput = h('input', { type: 'file', accept: 'image/*,application/pdf', hidden: true });
  cameraInput.onchange = () => readReceipt(cameraInput);
  uploadInput.onchange = () => readReceipt(uploadInput);
  app.replaceChildren(
    h('div', { class: 'card' },
      h('div', { class: 'line' }, h('b', {}, t.name), h('button', { class: 'sec', onclick: () => { location.hash = `#edit/${id}`; } }, 'Edit trip')),
      h('div', { class: 'mute' }, `${t.type} · ${t.country} · ${s.nights} night(s) · ${s.cap_note}${s.multi_country ? '' : ' ' + cur}`),
      s.total_local === null ? h('div', { class: 'big' }, 'Claim: one line per country') : h('div', { class: 'big' }, `Claim ${money(s.total_local, cur)}`),
      h('div', { class: 'mute' }, 'Enter each line in JPA under "Subsistence Expense", with its country, in the receipt currency:'),
      ...s.jpa.map(l => h('div', { class: 'line' }, h('span', {}, `${l.type}`, h('span', { class: 'mute' }, ` · ${l.country}`)), h('b', {}, money(l.amount, l.currency)))),
      s.ds_spent !== null && s.ds_spent > s.ds_claim ? h('div', { class: 'warn' }, `You spent ${money(s.ds_spent, cur)} on food; ${money(s.ds_claim, cur)} is claimable.`) : ''),
    h('div', { class: 'row' },
      h('button', { onclick: () => cameraInput.click() }, 'Take photo'),
      h('button', { onclick: () => uploadInput.click() }, 'Upload receipt'),
      h('button', { class: 'sec', onclick: () => receiptForm(t, null) }, 'Add by hand')),
    cameraInput, uploadInput,
    h('div', { class: 'card' }, h('b', {}, 'Receipts'),
      receipts.length ? '' : h('div', { class: 'mute' }, 'None yet.'),
      ...receipts.map(r => h('div', {}, h('div', { class: 'line' },
        h('span', {}, `${r.date} · ${r.merchant || r.category}${s.multi_country ? ' · ' + (r.country || t.country) : ''}`,
          r.has_image ? h('a', { href: `/api/receipts/${r.id}/image`, target: '_blank' }, (r.image_kind === 'pdf' ? ' (pdf)' : ' (image)')) : ' (no image)'),
        h('span', {}, money(r.claimable ?? r.amount, curOf(t, r.country || t.country)), ' ',
          h('button', { class: 'sec', onclick: () => receiptForm(t, null, r) }, 'Edit'), ' ',
          h('button', { class: 'del', onclick: async () => { if (confirm('Delete this receipt?')) { await api(`/api/receipts/${r.id}`, { method: 'DELETE' }); tripView(id); } } }, 'x'))),
        r.items.length ? h('div', { class: 'mute' }, (rc => `Paid ${money(r.amount, rc)} · yours ${money(r.my_share, rc)} · others owe ${money(r.amount - r.my_share, rc)} · claimable ${money(r.claimable ?? 0, rc)}`)(curOf(t, r.country || t.country))) : ''))),
    h('div', { class: 'row' },
      h('button', { onclick: () => { flash = `Saved "${t.name}"`; location.hash = ''; } }, 'Save trip'),
      h('a', { href: `/api/trips/${id}/export`, download: '' }, h('button', { class: 'sec', style: 'width:100%' }, 'Download claim pack'))),
    (() => {
      const d = inp('jpadate', 'date', (t.submitted_at || '').slice(0, 10), { max: new Date().toISOString().slice(0, 10) });
      const save = async v => { await api(`/api/trips/${id}/submit`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ date: v }) }); tripView(id); };
      return h('div', { class: 'card' },
        field('Date entered on JPA', d),
        h('div', { class: 'mute' }, t.submitted_at ? `Receipts are deleted on ${t.purge_on} (24 months after this date).` : 'Leave blank until you have entered the claim. Saving a date starts the 24 month receipt clock.'),
        h('div', { class: 'row' },
          h('button', { class: 'sec', onclick: () => { if (!d.value) { alert('Pick the date first.'); return; } save(d.value); } }, 'Save date'),
          t.submitted_at ? h('button', { class: 'sec', onclick: () => { if (confirm('Clear the date and stop the retention clock?')) save(''); } }, 'Clear') : ''));
    })(),
    h('div', { class: 'row' }, h('button', { class: 'sec', onclick: () => { location.hash = `#edit/${id}`; } }, 'Edit trip'),
      h('button', { class: 'del', onclick: async () => { if (confirm('Delete this trip and ALL its receipts?')) { await api(`/api/trips/${id}`, { method: 'DELETE' }); location.hash = ''; } } }, 'Delete trip')),
    s.warnings.length ? h('div', { class: 'card' }, h('b', {}, 'Check'), ...s.warnings.map(w => h('div', { class: 'warn' }, w))) : '');
}

// A percentage tip is a percentage of the bill before the tip, and the total paid already includes it.
function tipFromPercent(total, pct) { return Math.round(total * pct / (100 + pct) * 100) / 100; }

function receiptForm(t, scan, ex) {      // ex = a saved receipt being edited
  document.getElementById('busy')?.remove();
  const s = ex ? { ...ex } : (scan || {});
  const day = s.date || t.start.slice(0, 10);
  const rows = [];                                   // item rows: {qty, name, price, mine, alc, el}
  const itemsBox = h('div', {}), itemsInfo = h('div', { class: 'mute' }), result = h('div', { class: 'card', style: 'margin:8px 0' });

  const mineControl = (qty, val) => qty > 1
    ? inp('mine', 'number', Math.min(val, qty), { min: '0', max: String(qty), step: '1', title: `how many of the ${qty} were yours` })
    : h('input', { type: 'checkbox', ...(val ? { checked: true } : {}) });
  const addRow = it => {
    const qty0 = it.qty || 1;
    const row = { qty: qty0 };
    row.alc = h('input', { type: 'checkbox', ...(it.alcohol ? { checked: true } : {}) });
    row.name = inp('iname', 'text', it.name || '', { maxlength: 80, placeholder: 'Item' });
    row.price = inp('iprice', 'number', it.price ?? '', { step: '0.01', min: '0', placeholder: 'price' });
    row.qtyIn = inp('iqty', 'number', qty0, { min: '1', max: '99', step: '1', title: 'quantity' });
    row.mine = mineControl(qty0, it.mine_qty ?? qty0);
    const mineCap = q => q > 1 ? `How many of the ${q} were yours?` : 'Yours?';
    row.mineCap = h('span', {}, mineCap(qty0));
    row.mineBox = h('div', { class: 'col' }, row.mineCap, row.mine);
    row.qtyIn.onchange = () => {                      // changing the quantity swaps tick box <-> number
      const q = Math.max(1, Math.min(99, Math.floor(+row.qtyIn.value) || 1));
      row.qtyIn.value = q; row.qty = q;
      row.mine = mineControl(q, q);
      row.mineCap.textContent = mineCap(q);
      row.mineBox.replaceChildren(row.mineCap, row.mine);
      refresh();
    };
    const col = (cap, el, cls) => h('label', { class: 'col' + (cls ? ' ' + cls : '') }, h('span', {}, cap), el);
    row.el = h('div', { class: 'item' }, row.name,
      h('div', { class: 'irow' },
        col('How many', row.qtyIn), col('Total price', row.price), row.mineBox,
        col('Alcohol?', row.alc, 'tick'),
        h('button', { type: 'button', class: 'del', title: 'Remove this item', onclick: () => { rows.splice(rows.indexOf(row), 1); row.el.remove(); refresh(); } }, 'x')));
    row.el.addEventListener('input', refresh); row.el.addEventListener('change', refresh);
    rows.push(row); itemsBox.append(row.el);
  };
  const items = () => rows.map(r => ({
    name: r.name.value.trim(), qty: r.qty, price: +r.price.value || 0,
    mine_qty: r.qty > 1 ? Math.min(Math.max(+r.mine.value || 0, 0), r.qty) : (r.mine.checked ? 1 : 0),
    alcohol: r.alc.checked }));

  const f = h('form', { class: 'card' },
    h('b', {}, ex ? 'Edit receipt' : scan ? 'Check what was read' : 'Add receipt'),
    ex?.has_image && ex.image_kind === 'pdf' ? h('a', { href: `/api/receipts/${ex.id}/image`, target: '_blank' }, 'Open the PDF receipt') : '',
    ex?.has_image && ex.image_kind !== 'pdf' ? h('a', { href: `/api/receipts/${ex.id}/image`, target: '_blank' }, h('img', { class: 'thumb', src: `/api/receipts/${ex.id}/image`, alt: 'receipt' })) : '',
    scan?.image ? (scan.kind === 'pdf' ? h('a', { href: `/api/scan/${scan.image}`, target: '_blank' }, 'Open the PDF receipt')
      : h('a', { href: `/api/scan/${scan.image}`, target: '_blank' }, h('img', { class: 'thumb', src: `/api/scan/${scan.image}`, alt: 'receipt' }))) : '',
    field('Date', inp('date', 'date', day, { required: true, min: t.start.slice(0, 10), max: t.end.slice(0, 10) })),
    h('div', { id: 'ctywrap', hidden: tripCountries(t).length < 2 }, field('Country where this was bought',
      h('select', { name: 'country' }, tripCountries(t).map(c => h('option', { value: c.country }, `${c.country} (${c.currency})`))))),
    scan && !s.date ? h('div', { class: 'warn' }, 'No date found on the receipt: check this one.') : '',
    scan && s.date && s.date_candidates.length > 1 ? h('div', { class: 'mute' }, `Other readings: ${s.date_candidates.filter(x => x !== s.date).join(', ')}`) : '',
    field('Merchant', inp('merchant', 'text', s.merchant || '', { maxlength: 80 })),
    field('Type', h('select', { name: 'category' }, h('option', { value: 'meal' }, 'Food / drink (DS)'),
      h('option', { value: 'accommodation' }, 'Accommodation (NS actuals)'))),
    h('div', { class: 'two' },
      field(h('span', { id: 'totlbl' }, `Total paid (${t.currency})`), inp('amount', 'number', s.amount ?? '', { step: '0.01', min: '0.01', required: true })),
      field('Sales tax / VAT (all of it)', inp('tax', 'number', s.tax ?? 0, { step: '0.01', min: '0' }))),
    h('div', { class: 'two' },
      h('div', {}, h('label', {}, 'Tip / service charge'),
        h('div', { class: 'two' }, inp('tip', 'number', s.tip ?? 0, { step: '0.01', min: '0' }),
          h('select', { name: 'tipmode' }, h('option', { value: 'amount', id: 'tipcur' }, t.currency), h('option', { value: 'percent' }, '%'))),
        h('div', { class: 'mute', id: 'tiphint' })),
      h('div', { id: 'alcwrap' }, field('Alcohol: drinks cost, before tax', inp('alcohol', 'number', s.alcohol ?? 0, { step: '0.01', min: '0' })))),
    h('div', { id: 'liqwrap', hidden: true }, field('Tax charged on the alcohol (only if the receipt shows it separately)',
      inp('alcohol_tax', 'number', s.alcohol_tax ?? 0, { step: '0.01', min: '0' }))),
    h('b', {}, 'Items'),
    h('div', { class: 'mute' }, 'Tick what is yours. On a group bill, leave the rest unticked: the tax and tip follow your items and the rest is what the others owe you.'),
    itemsBox,
    h('div', { class: 'row' },
      h('button', { type: 'button', class: 'sec', onclick: () => { addRow({ qty: 1, price: '', mine_qty: 1 }); refresh(); } }, 'Add item'),
      h('button', { type: 'button', class: 'sec', onclick: () => { setAll(true); } }, 'All mine'),
      h('button', { type: 'button', class: 'sec', onclick: () => { setAll(false); } }, 'None mine')),
    itemsInfo, result,
    s.alcohol_suspected && !ex && !(s.items || []).length ? h('div', { class: 'warn' }, s.alcohol ? `Alcohol found on the receipt (${s.alcohol.toFixed(2)}). Check it; the tax and tip on it come off too.` : 'The receipt may include alcohol. Enter the cost of the drinks; it is not claimable.') : '',
    h('div', { class: 'warn' }, 'Only claim food you paid for. Meals provided free, or hospitality, are not claimable.'),
    h('div', { class: 'row' }, h('button', { type: 'submit' }, 'Save'),
      h('button', { type: 'button', class: 'sec', onclick: () => tripView(t.id) }, 'Cancel')));

  const setAll = v => { for (const r of rows) { if (r.qty > 1) r.mine.value = v ? r.qty : 0; else r.mine.checked = v; } refresh(); };
  const payload = () => {
    const d = Object.fromEntries(new FormData(f));
    const out = { country: d.country, date: d.date, merchant: d.merchant, category: d.category, amount: +d.amount || 0, tax: +d.tax || 0,
      alcohol_tax: +d.alcohol_tax || 0, tip: +d.tip || 0, alcohol: +d.alcohol || 0, items: items() };
    if (d.tipmode === 'percent') out.tip = tipFromPercent(out.amount - out.tax, out.tip);   // % of the bill before tax and tip
    if (out.items.length) out.alcohol = 0;
    return out;
  };
  let timer;
  const refresh = () => {
    const useItems = rows.length > 0;
    f.querySelector('#alcwrap').hidden = useItems;
    f.querySelector('#liqwrap').hidden = !useItems;
    const pct = f.tipmode.value === 'percent';
    f.querySelector('#tiphint').textContent = pct && f.amount.value && f.tip.value
      ? `= ${tipFromPercent(+f.amount.value - (+f.tax.value || 0), +f.tip.value).toFixed(2)} ${rcur()}` : '';
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const p = payload();
      result.hidden = !(useItems && p.amount > 0);
      itemsInfo.replaceChildren();
      if (!useItems) return;
      const sum = p.items.reduce((a, i) => a + i.price, 0), sub = p.amount - p.tax - p.tip;
      if (p.amount > 0 && Math.abs(sum - sub) > 0.02)
        itemsInfo.replaceChildren(h('div', { class: 'warn' }, `Items add up to ${sum.toFixed(2)} but total - tax - tip is ${sub.toFixed(2)}. Check a price, the tax or the tip.`));
      if (p.amount > 0) {
        try {
          const r = await api('/api/receipts/preview', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(p) });
          result.replaceChildren(
            h('div', { class: 'line' }, h('span', {}, 'Claimable (your food, its tax and tip)'), h('b', {}, money(r.claimable ?? 0, rcur()))),
            h('div', { class: 'line' }, h('span', {}, 'Your whole share (incl. drinks)'), h('span', {}, money(r.my_share ?? 0, rcur()))),
            h('div', { class: 'line' }, h('span', {}, 'The others owe you'), h('b', {}, money(p.amount - (r.my_share ?? 0), rcur()))));
        } catch (x) { result.replaceChildren(h('div', { class: 'warn' }, x.message)); }
      }
    }, 250);
  };
  f.category.value = s.category || 'meal';
  f.country.value = tripCountries(t).some(c => c.country === s.country) ? s.country : t.country;
  const rcur = () => curOf(t, f.country.value);
  const setCurrency = () => {
    f.querySelector('#totlbl').textContent = `Total paid (${rcur()})`;
    f.querySelector('#tipcur').textContent = rcur();
  };
  f.country.onchange = () => { setCurrency(); refresh(); };
  setCurrency();
  for (const it of (s.items || [])) addRow(it);
  for (const el of [f.amount, f.tax, f.tip, f.tipmode, f.alcohol_tax]) el.oninput = el.onchange = refresh;
  refresh();

  f.onsubmit = async e => {
    e.preventDefault();
    const d = payload();
    if (d.items.some(i => !i.name && !i.price)) { alert('Remove the empty item rows'); return; }
    if (s.image && !ex) { d.image = s.image; d.ocr_text = s.text || ''; }
    try { await api(ex ? `/api/receipts/${ex.id}` : `/api/trips/${t.id}/receipts`, { method: ex ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(d) });
      tripView(t.id); } catch (x) { alert(x.message); }
  };
  app.replaceChildren(f);
}

async function route() {
  const hsh = location.hash;
  try {
    if (hsh === '#new') newTripView();
    else if (hsh.startsWith('#edit/')) newTripView((await api(`/api/trips/${+hsh.slice(6)}`)).trip);
    else if (hsh.startsWith('#trip/')) await tripView(+hsh.slice(6));
    else await listView();
  } catch (x) { app.replaceChildren(h('p', { class: 'warn' }, x.message)); }
}
addEventListener('hashchange', route);
route();
