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
    if(N()){document.querySelectorAll('[data-web-only]').forEach(function(x){x.hidden=true});var p=document.querySelector('.lvnative');if(p)p.hidden=false}
    document.addEventListener('click',function(e){var t=e.target.closest('[data-native]');if(t&&N()){try{N()[t.dataset.native]()}catch(_){}}});
    if('serviceWorker' in navigator&&(location.protocol==='https:'||location.hostname==='localhost'||location.hostname==='127.0.0.1'))navigator.serviceWorker.register('/sw.js',{scope:'/'}).catch(function(){});
    sync();setInterval(sync,3000);window.addEventListener('bnb:poll',sync);
  });
  var deferred=null;
  window.addEventListener('beforeinstallprompt',function(e){e.preventDefault();deferred=e;var b=document.getElementById('lvinstall');if(b&&!N())b.hidden=false});
  document.addEventListener('click',function(e){if(e.target.closest('#lvinstall')&&deferred){deferred.prompt();deferred=null;e.target.closest('#lvinstall').hidden=true}});
})();
