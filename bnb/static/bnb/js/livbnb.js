/* LivBNB : pont avec l'application Android (window.LivBNBNative) et installation sur le téléphone. */
(function(){
  'use strict';
  function N(){try{return window.LivBNBNative&&window.LivBNBNative.isNative()?window.LivBNBNative:null}catch(e){return null}}
  var standalone=false;try{standalone=matchMedia('(display-mode: standalone)').matches||navigator.standalone===true}catch(e){}
  var ask=0,last='';
  function sync(){
    var n=N(),b=document.getElementById('lvbody');if(!n)return;
    try{
      var want=!!(b&&b.dataset.online),on=!!n.isTracking();
      if(want&&!on&&Date.now()-ask>20000){ask=Date.now();n.startTracking(b.dataset.agent||'',b.dataset.token||'',b.dataset.api||'')}
      if(!want&&on)n.stopTracking();
      var m=document.querySelector('[data-mission][data-state="proposee"]');
      if(m&&last!==m.dataset.mission){last=m.dataset.mission;n.notify('Nouvelle mission LivBNB',m.dataset.num+' · '+m.dataset.shop+' → '+m.dataset.commune)}
      // application 2.1 : écran allumé pendant une livraison, alerte économie de batterie
      var busy=!!document.querySelector('[data-mission][data-state]:not([data-state="proposee"])');
      if(typeof n.keepScreenOn==='function')n.keepScreenOn(busy);
      var bt=document.getElementById('lvbatt');
      if(bt&&typeof n.batteryOk==='function')bt.hidden=!want||n.batteryOk();
    }catch(e){}
  }
  document.addEventListener('DOMContentLoaded',function(){
    if(N()||standalone)document.body.classList.add('lvapp');
    if(N()){document.querySelectorAll('[data-web-only]').forEach(function(x){x.hidden=true});var p=document.querySelector('.lvnative');if(p)p.hidden=false;
      try{var v=N().version();document.querySelectorAll('[data-appver]').forEach(function(x){x.textContent=v})}catch(_){}
      // mise à jour de l'application : l'APK du serveur est plus récent que celui du téléphone
      var up=document.getElementById('lvupd');
      try{if(up&&typeof N().selfUpdate==='function'&&!N().selfUpdate())up=null}catch(_){}  // version Google Play : mises à jour par le Play Store
      if(up){var n=N(),fresh=typeof n.versionCode==='function'&&typeof n.installUpdate==='function',mine=3;try{if(fresh)mine=n.versionCode()}catch(_){}
        if(+up.dataset.code>mine){up.hidden=false;up.querySelectorAll('[data-upd-new]').forEach(function(x){x.hidden=!fresh});up.querySelectorAll('[data-upd-old]').forEach(function(x){x.hidden=fresh})}}}
    document.addEventListener('click',function(e){var t=e.target.closest('[data-native]');if(t&&N()){try{N()[t.dataset.native]()}catch(_){}}});
    // itinéraire : navigation guidée de l'application (le lien geo: reste pour le navigateur du téléphone)
    document.addEventListener('click',function(e){var t=e.target.closest('[data-nav]'),n=N();if(!t||!n||typeof n.navigate!=='function')return;var q=t.dataset.nav.split(',');e.preventDefault();try{n.navigate(+q[0],+q[1],t.dataset.mode||'d',t.dataset.label||'')}catch(_){}});
    document.addEventListener('click',function(e){var t=e.target.closest('[data-update]'),n=N(),up=document.getElementById('lvupd');if(!t||!n||!up)return;try{n.installUpdate(up.dataset.url);t.disabled=true;t.textContent='Téléchargement en cours…'}catch(_){}});
    if('serviceWorker' in navigator&&(location.protocol==='https:'||location.hostname==='localhost'||location.hostname==='127.0.0.1'))navigator.serviceWorker.register('/sw.js',{scope:'/'}).catch(function(){});
    sync();setInterval(sync,3000);window.addEventListener('bnb:poll',sync);
  });
  // preuve de remise : position GPS du téléphone ajoutée au formulaire de validation (sinon, la dernière position envoyée par l'application)
  document.addEventListener('submit',function(e){var f=e.target;if(!f.matches('form[data-proof]')||f.dataset.located||!navigator.geolocation)return;e.preventDefault();var b=f.querySelector('button[name=act]');if(b)b.disabled=true;
    function go(){f.dataset.located='1';var h=document.createElement('input');h.type='hidden';h.name='act';h.value='validate';f.appendChild(h);f.submit()}
    navigator.geolocation.getCurrentPosition(function(p){f.lat.value=p.coords.latitude.toFixed(6);f.lng.value=p.coords.longitude.toFixed(6);f.acc.value=Math.round(p.coords.accuracy);go()},go,{enableHighAccuracy:true,timeout:12000,maximumAge:30000})});
  var deferred=null;
  window.addEventListener('beforeinstallprompt',function(e){e.preventDefault();deferred=e;var b=document.getElementById('lvinstall');if(b&&!N())b.hidden=false});
  document.addEventListener('click',function(e){if(e.target.closest('#lvinstall')&&deferred){deferred.prompt();deferred=null;e.target.closest('#lvinstall').hidden=true}});
})();
