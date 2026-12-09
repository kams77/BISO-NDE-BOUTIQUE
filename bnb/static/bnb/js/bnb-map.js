/* Vraie carte (Leaflet 1.9, fond MapTiler) : suivi des livraisons, carte des livreurs, choix d'un emplacement.
   Chaque <div class="lmap" data-map="{…}"> est remplacé par une carte ; sans clé MapTiler ou sans connexion, le plan
   schématique reste affiché. Les itinéraires viennent du serveur BNB (/api/itineraire/, OpenRouteService).
   Les zones rafraîchies (data-poll) gardent la même carte : seuls les repères bougent. */
(function () {
  'use strict';
  var me = document.currentScript, CFG = me ? me.dataset : {};
  var TILES = CFG.tiles || '';
  var ATTR = CFG.attr || '© MapTiler © contributeurs OpenStreetMap';
  var ROUTER = CFG.router || '';
  var reg = {}, routes = {}, loading = null;

  function loadL() {
    if (window.L) return Promise.resolve(window.L);
    if (loading) return loading;
    loading = new Promise(function (ok, ko) {
      var l = document.createElement('link'); l.rel = 'stylesheet'; l.href = CFG.css; document.head.appendChild(l);
      var s = document.createElement('script'); s.src = CFG.js; s.async = true;
      s.onload = function () { ok(window.L); };
      s.onerror = function () { loading = null; ko(new Error('leaflet')); };
      document.head.appendChild(s);
    });
    return loading;
  }

  function path(d) { return '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="' + d + '" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>'; }
  var IC = {
    shop: path('M4 9l1.5-5h13L20 9M4 9v11h16V9M4 9h16M9 20v-6h6v6'),
    dest: path('M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z'),
    agent: path('M2 6h12v10H2zM14 10h4l3 3v3h-7M6.5 19.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM17.5 19.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4z'),
    pick: path('M4 9l1.5-5h13L20 9M4 9v11h16V9M4 9h16M9 20v-6h6v6')
  };
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function pin(kind, extra) {
    return L.divIcon({ className: 'lpin lpin-' + kind + (extra ? ' ' + extra : ''), html: '<span>' + (IC[kind] || IC.dest) + '</span>', iconSize: [36, 44], iconAnchor: [18, 42], popupAnchor: [0, -38] });
  }
  function dot(cls) {
    return L.divIcon({ className: 'lagent ' + cls, html: '<span>' + IC.agent + '</span>', iconSize: [38, 38], iconAnchor: [19, 19], popupAnchor: [0, -18] });
  }
  function ll(p) { return [p.lat, p.lng]; }
  function tip(p) { return '<b>' + esc(p.name) + '</b>' + (p.sub ? '<br>' + esc(p.sub) : ''); }

  // itinéraire par la route, calculé par le serveur BNB (OpenRouteService) ; en cas d'échec : ligne droite en pointillés
  function route(a, b) {
    var key = [a.lat.toFixed(3), a.lng.toFixed(3), b.lat.toFixed(4), b.lng.toFixed(4)].join(',');
    if (routes[key]) return routes[key];
    if (!ROUTER) return Promise.resolve(null);
    routes[key] = fetch(ROUTER + '?a=' + a.lat.toFixed(5) + ',' + a.lng.toFixed(5) + '&b=' + b.lat.toFixed(5) + ',' + b.lng.toFixed(5), { credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { return j && j.pts && j.pts.length ? j : null; })
      .catch(function () { delete routes[key]; return null; });
    return routes[key];
  }

  function mkmap(el, d) {
    el.innerHTML = '';
    el.classList.add('on');
    var map = L.map(el, { scrollWheelZoom: d.kind === 'pick', tap: true, zoomSnap: 0.5 });
    L.tileLayer(TILES, { maxZoom: 19, attribution: ATTR, referrerPolicy: 'strict-origin-when-cross-origin' }).addTo(map);
    map.attributionControl.setPrefix(false);
    var r = { map: map, el: el, layers: L.layerGroup().addTo(map), route: L.layerGroup().addTo(map), fitted: false, moved: false, d: d };
    map.on('dragstart zoomstart', function (e) { if (e && e.originalEvent !== undefined) r.moved = true; });
    el.addEventListener('pointerdown', function () { r.moved = true; }, { passive: true });
    return r;
  }

  function drawOrder(r, d) {
    var g = r.layers; g.clearLayers();
    var pts = [ll(d.shop), ll(d.dest)];
    L.marker(ll(d.shop), { icon: pin('shop'), title: d.shop.name, keyboard: false }).bindPopup(tip(d.shop)).addTo(g);
    L.marker(ll(d.dest), { icon: pin('dest', d.exact ? 'exact' : ''), title: d.dest.name, keyboard: false }).bindPopup(tip(d.dest) + (d.exact ? '' : '<br><i>Position approximative (commune)</i>')).addTo(g);
    if (d.agent) {
      L.marker(ll(d.agent), { icon: dot(d.agent.gps ? 'gps' : 'sim'), zIndexOffset: 1000, title: d.agent.name, keyboard: false })
        .bindPopup(tip(d.agent) + '<br>' + (d.agent.gps ? 'Position GPS du téléphone' : 'Dernière position GPS connue' + (d.agent.seen ? ' (' + esc(d.agent.seen) + ')' : ''))).addTo(g);
      pts.push(ll(d.agent));
    }
    // trajet : étape en cours en trait plein, étape suivante en pointillés
    var from = d.leg === 1 ? (d.agent || d.from || d.shop) : (d.leg === 2 ? (d.agent || d.shop) : null);
    var to = d.leg === 1 ? d.shop : (d.leg === 2 ? d.dest : null);
    r.route.clearLayers();
    if (d.leg === 1 || d.leg === 0) L.polyline([ll(d.shop), ll(d.dest)], { className: 'lroute next', weight: 4, dashArray: '2 9', interactive: false }).addTo(r.route);
    if (from && to) {
      var straight = L.polyline([ll(from), ll(to)], { className: 'lroute now', weight: 5, dashArray: '8 8', interactive: false }).addTo(r.route);
      route(from, to).then(function (rt) {
        if (!rt || r.d !== d) return;
        r.route.removeLayer(straight);
        L.polyline(rt.pts, { className: 'lroute now', weight: 6, interactive: false }).addTo(r.route);
        var info = r.el.parentNode && r.el.parentNode.querySelector('[data-route-info]');
        if (info) info.textContent = 'Par la route : ' + rt.km.toFixed(1).replace('.', ',') + ' km, environ ' + Math.max(1, Math.round(rt.min)) + ' min';
      });
    }
    fit(r, pts);
  }

  function drawFleet(r, d) {
    var g = r.layers; g.clearLayers(); r.route.clearLayers();
    var pts = [];
    (d.shops || []).forEach(function (s) { L.marker(ll(s), { icon: pin('shop'), title: s.name }).bindPopup(tip(s)).addTo(g); pts.push(ll(s)); });
    (d.missions || []).forEach(function (m) {
      if (m.pos) L.polyline([ll(m.pos), ll(m.leg === 1 ? m.shop : m.dest)], { className: 'lroute now', weight: 4, dashArray: '6 8', interactive: false }).addTo(r.route);
      L.marker(ll(m.dest), { icon: pin('dest'), title: m.num }).bindPopup('<b>' + esc(m.num) + '</b><br>' + esc(m.dest.name) + '<br>depuis ' + esc(m.shop.name)).addTo(g);
      pts.push(ll(m.dest));
    });
    (d.agents || []).forEach(function (a) {
      var cls = a.st !== 'actif' ? 'off' : (a.online ? (a.gps ? 'gps' : 'sim') : 'off');
      L.marker(ll(a), { icon: dot(cls), title: a.name, zIndexOffset: a.online ? 1000 : 0 })
        .bindPopup(tip(a) + '<br>' + (a.st !== 'actif' ? 'Suspendu' : a.online ? (a.gps ? 'En ligne · GPS' : 'En ligne · GPS ancien') : 'Hors ligne')).addTo(g);
      pts.push(ll(a));
    });
    fit(r, pts);
  }

  function fit(r, pts) {
    if (!pts.length) { r.map.setView([-4.33, 15.31], 12); return; }
    var b = L.latLngBounds(pts);
    if (!r.fitted || (!r.moved && !r.map.getBounds().contains(b))) {
      r.map.fitBounds(b, { padding: [36, 36], maxZoom: 16 });
      r.fitted = true;
    }
  }

  function drawPick(r, d) {
    var form = r.el.closest('form') || document;
    var inLat = form.querySelector('[name="' + d.in_lat + '"]'), inLng = form.querySelector('[name="' + d.in_lng + '"]');
    var status = form.querySelector('[data-pick-status="' + d.in_lat + '"]');
    r.map.setView(ll(d), d.set ? 17 : 14);
    var m = L.marker(ll(d), { icon: pin('pick', d.set ? 'exact' : 'faint'), draggable: true, autoPan: true, title: 'Déplacez le repère' }).addTo(r.layers);
    r.refit = function () { r.map.setView(m.getLatLng(), r.map.getZoom()); };
    function set(p, how) {
      m.setLatLng(p);
      m.getElement() && m.getElement().classList.remove('faint');
      if (inLat) inLat.value = (+p.lat).toFixed(6);
      if (inLng) inLng.value = (+p.lng).toFixed(6);
      if (status) status.textContent = how;
    }
    m.on('dragend', function () { set(m.getLatLng(), 'Emplacement choisi sur la carte.'); });
    r.map.on('click', function (e) { set(e.latlng, 'Emplacement choisi sur la carte.'); });
    var btn = form.querySelector('[data-locate="' + d.in_lat + '"]');
    if (btn) btn.addEventListener('click', function () {
      if (!navigator.geolocation) { if (status) status.textContent = 'Ce navigateur ne donne pas la position.'; return; }
      if (status) status.textContent = 'Recherche de votre position…';
      navigator.geolocation.getCurrentPosition(function (p) {
        set({ lat: p.coords.latitude, lng: p.coords.longitude }, 'Votre position actuelle (précision ± ' + Math.round(p.coords.accuracy) + ' m). Déplacez le repère si besoin.');
        r.map.setView([p.coords.latitude, p.coords.longitude], 17);
      }, function (e) {
        if (status) status.textContent = e.code === 1 ? 'Position refusée : autorisez la localisation, ou placez le repère à la main.' : 'Position introuvable : placez le repère à la main.';
      }, { enableHighAccuracy: true, timeout: 15000, maximumAge: 30000 });
    });
    var clear = form.querySelector('[data-unpick="' + d.in_lat + '"]');
    if (clear) clear.addEventListener('click', function () { if (inLat) inLat.value = ''; if (inLng) inLng.value = ''; if (status) status.textContent = 'Position retirée : la commune sera utilisée.'; });
  }

  function draw(r, d) {
    r.d = d;
    r.refit = function () { r.fitted = false; r.moved = false; draw(r, r.d); };
    if (d.kind === 'order') drawOrder(r, d);
    else if (d.kind === 'fleet') drawFleet(r, d);
  }

  function init(el) {
    var d; try { d = JSON.parse(el.dataset.map); } catch (e) { return; }
    var r = reg[d.id];
    if (r && r.el !== el && !document.body.contains(r.el) && d.kind !== 'pick') {
      // zone rafraîchie : on remet la carte existante à la place du nouveau bloc
      el.replaceWith(r.el);
      r.el.dataset.map = el.dataset.map;
      draw(r, d);
      setTimeout(function () { r.map.invalidateSize(); }, 0);
      return;
    }
    if (r && r.el === el) { draw(r, d); return; }
    r = reg[d.id] = mkmap(el, d);
    if (d.kind === 'pick') drawPick(r, d); else draw(r, d);
    setTimeout(function () { r.map.invalidateSize(); }, 50);
  }

  // sans fond de carte (clé MapTiler absente) : le plan schématique reste, le bouton « Utiliser ma position » marche quand même
  function gpsOnly(el) {
    if (el.dataset.gpsonly) return;
    el.dataset.gpsonly = '1';
    var d; try { d = JSON.parse(el.dataset.map); } catch (e) { return; }
    if (d.kind !== 'pick') return;
    var form = el.closest('form') || document;
    var inLat = form.querySelector('[name="' + d.in_lat + '"]'), inLng = form.querySelector('[name="' + d.in_lng + '"]');
    var status = form.querySelector('[data-pick-status="' + d.in_lat + '"]'), btn = form.querySelector('[data-locate="' + d.in_lat + '"]');
    if (btn) btn.addEventListener('click', function () {
      if (!navigator.geolocation) { if (status) status.textContent = 'Ce navigateur ne donne pas la position.'; return; }
      if (status) status.textContent = 'Recherche de votre position…';
      navigator.geolocation.getCurrentPosition(function (p) {
        if (inLat) inLat.value = p.coords.latitude.toFixed(6);
        if (inLng) inLng.value = p.coords.longitude.toFixed(6);
        if (status) status.textContent = 'Votre position actuelle est enregistrée (précision ± ' + Math.round(p.coords.accuracy) + ' m).';
      }, function (e) {
        if (status) status.textContent = e.code === 1 ? 'Position refusée : autorisez la localisation dans le navigateur.' : 'Position introuvable : la commune sera utilisée.';
      }, { enableHighAccuracy: true, timeout: 15000, maximumAge: 30000 });
    });
    var clear = form.querySelector('[data-unpick="' + d.in_lat + '"]');
    if (clear) clear.addEventListener('click', function () { if (inLat) inLat.value = ''; if (inLng) inLng.value = ''; if (status) status.textContent = 'Position retirée : la commune sera utilisée.'; });
  }

  function scan(root) {
    var els = (root || document).querySelectorAll('.lmap[data-map]');
    if (!els.length) return;
    if (!TILES) { els.forEach(gpsOnly); return; }
    loadL().then(function () { els.forEach(function (el) { if (document.body.contains(el)) init(el); }); }).catch(function () {});
  }
  window.BNBMap = { scan: scan };
  document.addEventListener('DOMContentLoaded', function () { scan(); });
  window.addEventListener('bnb:poll', function (e) { scan(e.detail || document); });
  // carte dans un bloc repliable : elle prend sa taille à l'ouverture
  document.addEventListener('toggle', function (e) {
    if (e.target.tagName !== 'DETAILS' || !e.target.open) return;
    e.target.querySelectorAll('.lmap.on').forEach(function (el) {
      for (var k in reg) if (reg[k].el === el) { reg[k].map.invalidateSize(); if (reg[k].refit) reg[k].refit(); }
    });
  }, true);
})();
