/* Caisse : vente à crédit (champs affichés au choix du paiement) et ventes sans connexion.
   Sans réseau, le ticket se fait sur l'appareil ; les ventes sont gardées et envoyées au serveur dès le retour
   de la connexion. Le serveur recalcule les prix et le stock ; il refuse ce qui n'est pas valable. */
(function () {
  var pos = document.getElementById('pos');
  if (!pos) return;
  var shop = pos.getAttribute('data-shop'), KQ = 'bnb-caisse-attente-' + shop, KT = 'bnb-caisse-ticket-' + shop;
  var ticket = document.getElementById('ticket'), bar = document.getElementById('offbar');
  var sel = document.querySelector('[data-paysel]'), cred = document.querySelector('[data-credit]');
  function tog() { if (sel && cred) cred.hidden = sel.value !== 'credit'; }
  if (sel) { sel.addEventListener('change', tog); tog(); }
  if ('serviceWorker' in navigator && (location.protocol === 'https:' || /^(localhost|127\.0\.0\.1)$/.test(location.hostname))) {
    navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(function () {});
  }
  function load(k, d) { try { return JSON.parse(localStorage.getItem(k)) || d; } catch (e) { return d; } }
  function save(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  function money(n) {
    var s = (Math.round(n * 100) / 100).toFixed(2).split('.');
    return '$' + s[0].replace(/\B(?=(\d{3})+(?!\d))/g, ' ') + (s[1] !== '00' ? ',' + s[1] : '');
  }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function cookie(n) { var m = document.cookie.match('(?:^|; )' + n + '=([^;]*)'); return m ? decodeURIComponent(m[1]) : ''; }
  function uid() { return 'off-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10); }
  var offline = false;

  function seed() {  // le ticket en cours (serveur) devient le ticket de l'appareil
    var t = load(KT, null);
    if (t) return t;
    t = {};
    var rows = ticket.querySelectorAll('[data-tl-v]');
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      t[r.getAttribute('data-tl-v')] = { q: +r.getAttribute('data-q'), name: r.getAttribute('data-name'), label: r.getAttribute('data-label'),
        price: +r.getAttribute('data-price'), sn: r.getAttribute('data-sn') === '1', stock: 9999 };
    }
    save(KT, t);
    return t;
  }

  function render() {
    var t = load(KT, {}), keys = Object.keys(t), total = 0, h = '<h2>Ticket <span class="pill warn">sans connexion</span></h2>';
    keys.forEach(function (k) {
      var l = t[k]; total += l.q * l.price;
      h += '<div class="tl"><span>' + esc(l.name) + ' <span class="mut small">' + esc(l.label) + '</span></span><div class="qty sm">' +
        '<button type="button" data-off-q="' + k + '" data-d="-1" aria-label="Moins">−</button><span class="num">' + l.q + '</span>' +
        '<button type="button" data-off-q="' + k + '" data-d="1" aria-label="Plus">+</button></div><b class="num">' + money(l.q * l.price) + '</b></div>';
    });
    if (!keys.length) h += '<p class="mut">Touchez une taille pour l’ajouter au ticket.</p>';
    h += '<div class="total"><span>Total (vérifié à l’envoi)</span><b class="num">' + money(total) + '</b></div>';
    h += '<form class="form" data-off-pay>';
    keys.forEach(function (k) { if (t[k].sn) h += '<label class="f">N° de série ou IMEI · ' + esc(t[k].name) + '<input name="sn_' + k + '" required autocomplete="off"></label>'; });
    h += '<label class="f">Client (facultatif)<input name="client"></label><label class="f">Téléphone du client (facultatif)<input name="phone" inputmode="tel"></label>' +
      '<label class="f">Paiement<select name="pay"><option value="especes">Espèces</option><option value="mobile">Mobile Money</option><option value="carte">Carte bancaire</option></select></label>' +
      '<button class="btn hot wide"' + (keys.length ? '' : ' disabled') + '>Encaisser ' + money(total) + '</button></form>';
    if (keys.length) h += '<button type="button" class="btn sm" data-off-clear>Vider le ticket</button>';
    ticket.innerHTML = h;
  }

  function status(msg, bad) {
    var n = load(KQ, []).length;
    if (!msg && !n && !offline) { bar.hidden = true; return; }
    bar.hidden = false;
    bar.className = 'offbar' + (bad ? ' bad' : '');
    bar.innerHTML = (msg || (offline ? '<b>Sans connexion.</b> Les ventes sont gardées sur cet appareil et envoyées dès le retour du réseau.' : '')) +
      (n ? ' <span class="pill">' + n + ' vente' + (n > 1 ? 's' : '') + ' en attente</span>' + (offline ? '' : ' <button type="button" class="btn sm" data-off-sync>Envoyer maintenant</button>') : '');
  }

  function goOffline() {
    if (offline) return;
    offline = true;
    seed();
    render();
    status();
  }

  document.addEventListener('submit', function (e) {
    var f = e.target;
    if (!offline || !pos.contains(f)) return;
    e.preventDefault();
    var t = load(KT, {});
    if (f.hasAttribute('data-off-add')) {
      var k = f.getAttribute('data-v'), l = t[k] || { q: 0, name: f.getAttribute('data-name'), label: f.getAttribute('data-label'),
        price: +f.getAttribute('data-price'), sn: f.getAttribute('data-sn') === '1', stock: +f.getAttribute('data-stock') };
      l.q += 1; t[k] = l; save(KT, t); render();
    } else if (f.hasAttribute('data-off-pay')) {
      var keys = Object.keys(t);
      if (!keys.length) return;
      var sale = { uid: uid(), at: new Date().toISOString(), lines: keys.map(function (k) { return [+k, t[k].q]; }), pay: f.pay.value,
        client: f.client.value, phone: f.phone.value, serials: {} };
      keys.forEach(function (k) { if (f['sn_' + k]) sale.serials[k] = f['sn_' + k].value; });
      var q = load(KQ, []); q.push(sale); save(KQ, q); save(KT, {});
      render();
      status('<b>Vente enregistrée sur l’appareil</b> (' + money(keys.reduce(function (s, k) { return s + t[k].q * t[k].price; }, 0)) + '). Le ticket officiel sera disponible après l’envoi.');
      if (navigator.onLine) sync();
    }
  }, true);

  document.addEventListener('click', function (e) {
    var b = e.target.closest ? e.target.closest('[data-off-q],[data-off-clear],[data-off-sync]') : null;
    if (!b) return;
    if (b.hasAttribute('data-off-sync')) { sync(); return; }
    var t = load(KT, {});
    if (b.hasAttribute('data-off-clear')) t = {};
    else { var k = b.getAttribute('data-off-q'); t[k].q += +b.getAttribute('data-d'); if (t[k].q <= 0) delete t[k]; }
    save(KT, t); render();
  });

  var busy = false;
  function sync() {
    var q = load(KQ, []);
    if (busy || !q.length || !navigator.onLine) return;
    busy = true;
    fetch(pos.getAttribute('data-sync'), { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': cookie('csrftoken') || pos.getAttribute('data-csrf') },
      body: JSON.stringify({ sales: q }) })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (res) {
        var done = {}, errs = [];
        (res.results || []).forEach(function (x) { if (x.ok) done[x.uid] = 1; else errs.push(x.error); });
        var left = q.filter(function (s) { return !done[s.uid]; });
        save(KQ, left);
        var n = q.length - left.length;
        if (errs.length) status('<b>' + errs.length + ' vente(s) refusée(s) :</b> ' + esc(errs[0]), true);
        else status('<b>' + n + ' vente(s) faite(s) sans connexion envoyée(s).</b> Stock et caisse sont à jour.');
        busy = false;
        if (n && !errs.length && !Object.keys(load(KT, {})).length) setTimeout(function () { location.reload(); }, 1500);
      })
      .catch(function () { busy = false; status('<b>Envoi impossible pour le moment.</b> Nouvel essai au retour du réseau.', true); });
  }

  window.addEventListener('offline', goOffline);
  window.addEventListener('online', function () {
    if (Object.keys(load(KT, {})).length) { status('<b>Connexion revenue.</b> Terminez ce ticket : il sera envoyé tout de suite.'); sync(); return; }
    var was = offline; offline = false; status(); sync();
    if (was && !load(KQ, []).length) location.reload();
  });
  if (!navigator.onLine) goOffline(); else { save(KT, null); localStorage.removeItem(KT); status(); sync(); }
})();
