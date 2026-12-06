/* Boutique nde Biso : pont entre l'application et l'API locale (PHP + MySQL).
   Fournit à l'application la même interface que la version en ligne (collections, documents,
   mises à jour en direct) en interrogeant l'API toutes les 1,5 seconde. */
(function () {
  'use strict';
  var API = 'api/index.php';
  var POLL_MS = 1500, POLL_HIDDEN_MS = 6000;
  var seq = 0, me = null, data = {}, cfgDoc = null;
  var colL = {}, docL = {}, authL = [];

  function BnbError(code, message, status) { var e = new Error(message || code); e.code = code; e.status = status; return e; }
  function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }

  async function call(a, body, query) {
    var r, j = null;
    try {
      r = await fetch(API + '?a=' + a + (query || ''), {
        method: body ? 'POST' : 'GET', credentials: 'same-origin', cache: 'no-store',
        headers: body ? { 'Content-Type': 'application/json', 'X-BNB': '1' } : {},
        body: body ? JSON.stringify(body) : undefined
      });
    } catch (e) { throw BnbError('unavailable', 'Le serveur BNB ne répond pas.'); }
    try { j = await r.json(); } catch (e) {}
    if (!r.ok) throw BnbError((j && j.error) || 'unavailable', (j && j.message) || ('Erreur ' + r.status + ' du serveur.'), r.status);
    return j;
  }

  /* ---------- état local ---------- */
  function setMe(m) { var b = JSON.stringify(me); me = m || null; if (JSON.stringify(me) !== b) authL.forEach(function (f) { try { f(me); } catch (e) { console.error(e); } }); }
  function strip(d) { var o = Object.assign({}, d); delete o.id; return o; }
  function snap(col) {
    var L = Object.values(data[col] || {});
    return { size: L.length, metadata: { fromCache: false }, docs: L.map(function (d) { return { id: d.id, data: function () { return strip(d); } }; }) };
  }
  function docSnap(path) {
    var p = path.split('/'), col = p[0], id = p[1];
    var d = col === 'config' ? (id === 'platform' ? cfgDoc : null) : (data[col] || {})[id];
    return { id: id, exists: !!d, data: function () { return d ? strip(d) : undefined; } };
  }
  function emit(col) { (colL[col] || []).forEach(function (cb) { try { cb(snap(col)); } catch (e) { console.error(e); } }); }
  function emitDoc(path) { (docL[path] || []).forEach(function (cb) { try { cb(docSnap(path)); } catch (e) { console.error(e); } }); }
  function apply(col, id, op, d) {
    if (col === 'config') { if (id === 'platform') cfgDoc = op === 'd' ? null : strip(d || {}); return; }
    data[col] = data[col] || {};
    if (op === 'd') delete data[col][id]; else data[col][id] = Object.assign({}, d, { id: id });
  }
  function emitAll() { Object.keys(colL).forEach(emit); Object.keys(docL).forEach(emitDoc); }

  async function load() {
    var j = await call('boot');
    seq = j.seq || 0; data = {};
    Object.keys(j.data || {}).forEach(function (c) { data[c] = {}; j.data[c].forEach(function (d) { data[c][d.id] = d; }); });
    cfgDoc = j.config ? strip(j.config) : null;
    setMe(j.me);
    emitAll();
  }

  /* ---------- bandeau « serveur injoignable » ---------- */
  var banner = null;
  function showOffline(msg) {
    if (!banner) {
      banner = document.createElement('div');
      banner.setAttribute('role', 'alert');
      banner.style.cssText = 'position:fixed;left:50%;top:12px;transform:translateX(-50%);z-index:9999;background:#7f1d1d;color:#fff;padding:10px 16px;border-radius:10px;font:600 14px system-ui,sans-serif;box-shadow:0 10px 30px rgba(0,0,0,.3);max-width:92vw';
      document.body.appendChild(banner);
    }
    banner.textContent = msg || 'Le serveur BNB ne répond pas : vérifiez qu’Apache (ou PHP) et MySQL sont démarrés. Nouvel essai automatique…';
  }
  function hideOffline() { if (banner) { banner.remove(); banner = null; } }

  var ready = (async function () {
    for (;;) {
      try { await load(); hideOffline(); return true; }
      catch (e) {
        if (e.code === 'not_installed') { location.href = 'install/'; return new Promise(function () {}); }
        showOffline(e.code === 'db_unavailable' ? e.message : null);
        await sleep(3000);
      }
    }
  })();

  /* ---------- mises à jour en direct ---------- */
  var busy = false, fails = 0;
  async function poll() {
    if (busy) return; busy = true;
    try {
      var j = await call('changes', null, '&since=' + seq);
      fails = 0; hideOffline();
      if (j.reset) { await load(); return; }
      var cols = {}, docs = {};
      (j.changes || []).forEach(function (c) { apply(c.col, c.id, c.op, c.data); cols[c.col] = 1; docs[c.col + '/' + c.id] = 1; });
      seq = Math.max(seq, j.seq || 0);
      Object.keys(cols).forEach(function (c) { if (c !== 'config') emit(c); });
      Object.keys(docs).forEach(function (p) { if (docL[p]) emitDoc(p); });
      setMe(j.me);
    } catch (e) { if (++fails >= 3) showOffline(); }
    finally { busy = false; }
  }
  (async function loop() { await ready; for (;;) { await sleep(document.hidden ? POLL_HIDDEN_MS : POLL_MS); await poll(); } })();

  /* ---------- interface attendue par l'application ---------- */
  var db = {
    collection: function (col) {
      return {
        onSnapshot: function (cb, onErr) {
          (colL[col] = colL[col] || []).push(cb);
          ready.then(function () { cb(snap(col)); }).catch(function (e) { if (onErr) onErr(e); });
          return function () { colL[col] = (colL[col] || []).filter(function (f) { return f !== cb; }); };
        }
      };
    },
    doc: function (path) {
      var p = path.split('/'), col = p[0], id = p[1];
      return {
        onSnapshot: function (cb, onErr) {
          (docL[path] = docL[path] || []).push(cb);
          ready.then(function () { cb(docSnap(path)); }).catch(function (e) { if (onErr) onErr(e); });
          return function () { docL[path] = (docL[path] || []).filter(function (f) { return f !== cb; }); };
        },
        get: async function () { await ready; return docSnap(path); },
        set: async function (d) {
          var j = await call('set', { col: col, id: id, data: d });
          apply(col, id, 's', j.doc || Object.assign({}, d, { id: id }));
          if (col !== 'config') emit(col);
          emitDoc(path);
          return true;
        },
        delete: async function () {
          await call('del', { col: col, id: id });
          apply(col, id, 'd'); emit(col); emitDoc(path);
          return true;
        }
      };
    }
  };
  var downloads = {
    save: async function (o) {
      var type = /\.json$/i.test(o.filename) ? 'application/json' : (/\.csv$/i.test(o.filename) ? 'text/csv;charset=utf-8' : 'application/octet-stream');
      var a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([o.data], { type: type }));
      a.download = o.filename; document.body.appendChild(a); a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1500);
      return true;
    }
  };
  var user = { can: async function () { return true; } };

  window.claude = {
    use: async function (name) {
      if (name === 'db') { await ready; return db; }
      if (name === 'downloads') return downloads;
      if (name === 'user') return user;
      return null;
    }
  };

  window.BNB_LOCAL = {
    me: function () { return me; },
    onAuth: function (f) { authL.push(f); },
    login: async function (login, password, space) { var j = await call('login', { login: login, password: password, space: space }); await load(); setMe(j.me); return j.me; },
    logout: async function () { var j = await call('logout', {}); await load(); setMe(j.me); return j.me; },
    agentLogin: async function (agentId, code) { var j = await call('agent_login', { agentId: agentId, code: code }); setMe(j.me); return j.me; },
    agentLogout: async function () { var j = await call('agent_logout', {}); setMe(j.me); return j.me; },
    register: async function (o) { var j = await call('register', o); await load(); setMe(j.me); return j.me; },
    passwd: async function (oldPw, newPw) { return call('passwd', { old: oldPw, new: newPw }); },
    staffCreate: async function (o) { return call('staff_create', o); },
    staffDisable: async function (adminId) { return call('staff_disable', { adminId: adminId }); },
    /* photo d'article : envoyée au serveur, enregistrée dans uploads/<boutique>/ */
    upload: async function (blob, shopId) {
      var fd = new FormData(), r, j = null;
      fd.append('shopId', shopId);
      fd.append('file', blob, 'photo.' + (blob.type === 'image/webp' ? 'webp' : blob.type === 'image/png' ? 'png' : 'jpg'));
      try { r = await fetch(API + '?a=upload', { method: 'POST', credentials: 'same-origin', headers: { 'X-BNB': '1' }, body: fd }); }
      catch (e) { throw BnbError('unavailable', 'Le serveur BNB ne répond pas.'); }
      try { j = await r.json(); } catch (e) {}
      if (!r.ok) throw BnbError((j && j.error) || 'upload_failed', (j && j.message) || 'Envoi de la photo impossible.', r.status);
      return { id: j.id, url: j.url };
    }
  };
})();
