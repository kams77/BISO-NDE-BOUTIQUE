/* Boutique nde Biso : dessins des articles et petites aides d’interface. */
const rgb=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16));
const HK='stroke="#8d8a83" fill="none" stroke-linecap="round" stroke-linejoin="round"';
const hex=c=>/^#[0-9a-f]{6}$/i.test(String(c||''))?c:'#888888';
const mix=(a,b,t)=>{const x=rgb(a),y=rgb(b);return'#'+x.map((v,i)=>Math.round(v+(y[i]-v)*t).toString(16).padStart(2,'0')).join('')};
const luma=h=>{const[r,g,b]=rgb(h);return(.299*r+.587*g+.114*b)/255};
const SH={tshirt:'M62 42L84 32Q100 46 116 32L138 42L166 72L146 88L136 78L136 172L64 172L64 78L54 88L34 72Z',chemise:'M64 40L86 30L100 50L114 30L136 40L166 128L148 134L136 86L136 174L64 174L64 86L52 134L34 128Z',robe:'M80 30L90 30Q100 46 110 30L120 30L124 72Q118 82 122 92L160 172Q100 184 40 172L78 92Q82 82 76 72Z',pantalon:'M68 30L132 30L142 174L112 174L100 82L88 174L58 174Z',costume:'M62 38L86 30L100 76L114 30L138 38L166 130L148 136L138 90L138 174L62 174L62 90L52 136L34 130Z',jupe:'M74 52L126 52L152 164Q100 176 48 164Z',chaussure:'M28 134Q30 104 52 100L80 98Q96 114 122 116L160 122Q178 128 174 146L28 146Z',sac:'M48 82L152 82L162 168L38 168Z',pagne:'M34 76L166 76L166 156L34 156Z'};
const DET={
 tshirt:d=>`<path d="M84 32Q100 50 116 32" fill="none" stroke="${d}" stroke-width="3"/>`,
 chemise:d=>`<path d="M86 30L100 50L90 58Z M114 30L100 50L110 58Z" fill="${d}"/><path d="M100 50V174" stroke="${d}" stroke-width="2"/>`+[72,98,124,150].map(y=>`<circle cx="106" cy="${y}" r="2.6" fill="${d}"/>`).join(''),
 robe:d=>`<path d="M78 92Q100 100 122 92" fill="none" stroke="${d}" stroke-width="3"/>`,
 pantalon:d=>`<path d="M68 30H132L133 42H67Z" fill="${d}"/><path d="M100 42V80" stroke="${d}" stroke-width="2"/>`,
 costume:d=>`<path d="M90 33L100 76L110 33Z" fill="#fff"/><path d="M100 40L104 48L100 72L96 48Z" fill="${d}"/><path d="M86 30L94 88L100 76Z M114 30L106 88L100 76Z" fill="${d}"/><circle cx="100" cy="112" r="3" fill="${d}"/><circle cx="100" cy="134" r="3" fill="${d}"/><path d="M70 132H88" stroke="${d}" stroke-width="3"/>`,
 jupe:d=>`<path d="M74 52H126L128 64H72Z" fill="${d}"/><path d="M88 64L80 168M100 64V172M112 64L120 168" stroke="${d}" stroke-width="1.6" opacity=".6"/>`,
 chaussure:d=>`<path d="M28 146H176Q176 156 166 158H36Q28 156 28 146Z" fill="${d}"/><path d="M84 106L94 100M92 112L102 106M100 116L110 110" stroke="#fff" stroke-width="3" stroke-linecap="round"/>`,
 sac:d=>`<path d="M72 82Q72 42 100 42Q128 42 128 82" fill="none" stroke="${d}" stroke-width="8" stroke-linecap="round"/><path d="M48 104H152" stroke="${d}" stroke-width="2"/>`,
 pagne:d=>`<path d="M34 104H166M34 132H166" stroke="${d}" stroke-width="2" opacity=".55"/><path d="M166 76Q182 96 166 116" fill="none" stroke="${d}" stroke-width="3"/>`
};
const HANG={
 tshirt:`<path d="M100 28V20a6 6 0 1 0-6-6" ${HK} stroke-width="3"/><path d="M66 41L100 26L134 41" ${HK} stroke-width="4"/>`,
 pantalon:`<path d="M100 22V15a6 6 0 1 0-6-6" ${HK} stroke-width="3"/><path d="M62 22H138" ${HK} stroke-width="4"/><path d="M73 22V33M127 22V33" ${HK} stroke-width="3"/>`,
 jupe:`<path d="M100 30V23a6 6 0 1 0-6-6" ${HK} stroke-width="3"/><path d="M68 30H132" ${HK} stroke-width="4"/><path d="M80 30V54M120 30V54" ${HK} stroke-width="2"/>`
};
HANG.chemise=HANG.robe=HANG.costume=HANG.tshirt;
const SHY={chaussure:164,sac:174,pagne:162,jupe:176};
function garment(p,id){
  const c=hex(p.color),k=SH[p.kind]?p.kind:'tshirt',dk=mix(c,'#000000',.38),light=luma(c)>.62;
  const ring=light?'#1f3fd6':'#ffc21a',dotc=light?'#e2461b':'#ffffff';
  const wax=p.wax?`<pattern id="w${id}" width="26" height="26" patternUnits="userSpaceOnUse" patternTransform="rotate(20)"><rect width="26" height="26" fill="${c}"/><circle cx="13" cy="13" r="8" fill="${ring}"/><circle cx="13" cy="13" r="4.5" fill="${c}"/><circle cx="13" cy="13" r="2" fill="${dotc}"/><circle cx="0" cy="0" r="3" fill="${dotc}"/><circle cx="26" cy="0" r="3" fill="${dotc}"/><circle cx="0" cy="26" r="3" fill="${dotc}"/><circle cx="26" cy="26" r="3" fill="${dotc}"/></pattern>`:`<pattern id="t${id}" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><path d="M0 0V5" stroke="${dk}" stroke-width="1" opacity=".16"/></pattern>`;
  return`<defs>${wax}<linearGradient id="g${id}" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity=".26"/><stop offset=".55" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".22"/></linearGradient></defs>${HANG[k]||''}<path d="${SH[k]}" fill="${p.wax?`url(#w${id})`:c}" stroke="${dk}" stroke-width="2" stroke-linejoin="round"/>${p.wax?'':`<path d="${SH[k]}" fill="url(#t${id})"/>`}<path d="${SH[k]}" fill="url(#g${id})"/>${DET[k](dk)}`;
}
const HWD={
 ciment:(c,d)=>`<path d="M48 66Q42 62 46 56H154Q158 62 152 66L160 160Q162 172 150 172H50Q38 172 40 160Z" fill="${c}" stroke="${d}" stroke-width="2"/><path d="M46 56H154" stroke="${d}" stroke-width="3"/><path d="M58 72Q100 66 142 72" fill="none" stroke="#fff" stroke-width="3" opacity=".35"/><rect x="62" y="96" width="76" height="46" rx="5" fill="#fff" opacity=".92"/><text x="100" y="117" text-anchor="middle" font-family="DM Sans,sans-serif" font-weight="700" font-size="15" fill="${d}">50 kg</text><path d="M78 129H122" stroke="${d}" stroke-width="3" opacity=".45"/>`,
 barre:(c,d)=>[0,1,2,3,4].map(i=>{const a=`M26 ${162-i*12}L170 ${92-i*12}`;return`<path d="${a}" stroke="${d}" stroke-width="10" stroke-linecap="round"/><path d="${a}" stroke="${c}" stroke-width="7" stroke-linecap="round"/><path d="${a}" stroke="${d}" stroke-width="7" stroke-dasharray="2 6" opacity=".5"/>`}).join('')+`<path d="M60 152L64 92M98 134L102 74" stroke="#8d8a83" stroke-width="3" stroke-linecap="round"/>`,
 tole:(c,d)=>`<path d="M76 150L176 90V97L76 157Z" fill="${d}"/><path d="M30 120L130 60L176 90L76 150Z" fill="${c}" stroke="${d}" stroke-width="2" stroke-linejoin="round"/>`+[1,2,3,4,5,6].map(i=>{const x=30+46*i/7,y=120+30*i/7;return`<path d="M${x.toFixed(1)} ${y.toFixed(1)}L${(x+100).toFixed(1)} ${(y-60).toFixed(1)}" stroke="${i%2?d:'#fff'}" stroke-width="${i%2?3:2}" opacity="${i%2?.35:.55}"/>`}).join(''),
 peinture:(c,d)=>`<path d="M58 80Q100 26 142 80" fill="none" stroke="#6f6c66" stroke-width="3"/><path d="M56 78L144 78L136 168Q100 178 64 168Z" fill="#eceae4" stroke="#8d8a83" stroke-width="2"/><path d="M60 104H140L137 142H63Z" fill="${c}"/><ellipse cx="100" cy="78" rx="44" ry="10" fill="${c}" stroke="#8d8a83" stroke-width="2"/><path d="M118 82q0 22 5 22t5-20" fill="${c}"/><path d="M70 114H112" stroke="#fff" stroke-width="4" opacity=".6"/>`,
 cable:(c,d)=>`<circle cx="98" cy="106" r="56" fill="none" stroke="${d}" stroke-width="30"/><circle cx="98" cy="106" r="56" fill="none" stroke="${c}" stroke-width="26"/>`+[46,52,58,64].map(r=>`<circle cx="98" cy="106" r="${r}" fill="none" stroke="${d}" stroke-width="1.4" opacity=".4"/>`).join('')+`<path d="M150 132Q178 150 170 172" fill="none" stroke="${c}" stroke-width="7" stroke-linecap="round"/><path d="M170 172l-2 8" stroke="#c87533" stroke-width="5" stroke-linecap="round"/>`,
 tuyau:(c,d)=>`<g transform="rotate(-22 100 112)"><rect x="18" y="124" width="150" height="22" fill="${mix(c,'#000000',.15)}" stroke="${d}" stroke-width="2"/><ellipse cx="168" cy="135" rx="6" ry="11" fill="${d}"/><rect x="26" y="88" width="156" height="32" fill="${c}" stroke="${d}" stroke-width="2"/><path d="M28 96H180" stroke="#fff" stroke-width="3" opacity=".5"/><ellipse cx="182" cy="104" rx="8" ry="16" fill="${d}"/><ellipse cx="182" cy="104" rx="4.5" ry="11" fill="#3b3a36"/></g>`,
 marteau:(c,d)=>`<g transform="rotate(-35 100 104)"><rect x="92" y="62" width="16" height="118" rx="7" fill="#b5713a" stroke="#6e4220" stroke-width="2"/><path d="M92 150H108" stroke="#6e4220" stroke-width="2" opacity=".5"/><path d="M60 40H136Q146 40 146 50V62H60Q50 62 50 51Q50 40 60 40Z" fill="${c}" stroke="${d}" stroke-width="2"/><path d="M146 44L166 34V64L146 58Z" fill="${c}" stroke="${d}" stroke-width="2"/></g>`,
 perceuse:(c,d)=>`<path d="M92 108H122L114 164H86Z" fill="${c}" stroke="${d}" stroke-width="2"/><rect x="70" y="160" width="60" height="18" rx="5" fill="${d}"/><path d="M42 70H140Q156 70 156 86V96Q156 110 140 110H42Q30 110 30 98V82Q30 70 42 70Z" fill="${c}" stroke="${d}" stroke-width="2"/><path d="M46 80H62M46 88H62M46 96H62" stroke="${d}" stroke-width="2.5" opacity=".6"/><rect x="156" y="79" width="16" height="24" rx="3" fill="#57534e"/><path d="M172 88H196V94H172Z" fill="#a8a29e"/><path d="M98 114h10v14h-10z" fill="${d}"/>`,
 vis:(c,d)=>`<g transform="rotate(32 100 100)"><path d="M90 46H110L106 150L100 170L94 150Z" fill="${c}" stroke="${d}" stroke-width="2" stroke-linejoin="round"/>`+[0,1,2,3,4,5,6,7].map(i=>`<path d="M${(89+i*.4).toFixed(1)} ${58+i*12}L${(111-i*.4).toFixed(1)} ${64+i*12}" stroke="${d}" stroke-width="2"/>`).join('')+`<ellipse cx="100" cy="44" rx="27" ry="10" fill="${c}" stroke="${d}" stroke-width="2"/><path d="M86 42L114 46" stroke="${d}" stroke-width="4" stroke-linecap="round"/></g>`,
 cadenas:(c,d)=>`<path d="M70 94V70a30 30 0 0 1 60 0V94" fill="none" stroke="#8d8a83" stroke-width="12"/><path d="M70 94V70a30 30 0 0 1 60 0V94" fill="none" stroke="#c9c6bf" stroke-width="5"/><rect x="50" y="88" width="100" height="82" rx="14" fill="${c}" stroke="${d}" stroke-width="2"/><path d="M58 98H142" stroke="#fff" stroke-width="3" opacity=".4"/><circle cx="100" cy="124" r="9" fill="${d}"/><path d="M96 128h8l-2 20h-4z" fill="${d}"/>`,
 brouette:(c,d)=>`<path d="M116 122L184 152" stroke="#57534e" stroke-width="6" stroke-linecap="round"/><path d="M58 148L132 124M112 128L120 170" stroke="#57534e" stroke-width="5" stroke-linecap="round"/><path d="M26 76H156L134 130H50Z" fill="${c}" stroke="${d}" stroke-width="2" stroke-linejoin="round"/><path d="M34 86H150" stroke="#fff" stroke-width="3" opacity=".35"/><circle cx="56" cy="150" r="21" fill="#292524"/><circle cx="56" cy="150" r="8" fill="#a8a29e"/>`,
 casque:(c,d)=>`<path d="M42 132Q42 56 100 56Q158 56 158 132Z" fill="${c}" stroke="${d}" stroke-width="2"/><path d="M100 56V132M78 60Q70 92 70 132M122 60Q130 92 130 132" stroke="${d}" stroke-width="3" opacity=".25" fill="none"/><path d="M26 130H174Q176 144 162 144H38Q24 144 26 130Z" fill="${c}" stroke="${d}" stroke-width="2"/><path d="M60 80Q80 64 104 64" stroke="#fff" stroke-width="5" opacity=".45" fill="none" stroke-linecap="round"/>`
};
const HSY={ciment:176,barre:170,tole:166,peinture:174,cable:174,tuyau:168,marteau:176,perceuse:182,vis:176,cadenas:174,brouette:174,casque:150};
function artSvg(p,cls){
  cls=cls||'';
  if(HWD[p.kind]){const c=hex(p.color),id=String(p.id||'new').replace(/[^a-z0-9]/gi,'')+cls,d=mix(c,'#000000',.4);return`<svg class="art ${cls}" viewBox="0 0 200 200" preserveAspectRatio="xMidYMid slice" aria-hidden="true"><defs><linearGradient id="b${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${mix(c,'#eef2f8',.84)}"/><stop offset="1" stop-color="${mix(c,'#eef2f8',.84)}"/></linearGradient></defs><rect x="-40" y="-40" width="280" height="280" fill="url(#b${id})"/><ellipse cx="100" cy="${HSY[p.kind]||174}" rx="66" ry="7" fill="#000" opacity=".13"/>${HWD[p.kind](c,d)}</svg>`}
  const c=hex(p.color),k=SH[p.kind]?p.kind:'tshirt',id=String(p.id||'new').replace(/[^a-z0-9]/gi,'')+cls;
  return`<svg class="art ${cls}" viewBox="0 0 200 200" preserveAspectRatio="xMidYMid slice" aria-hidden="true"><defs><linearGradient id="b${id}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${mix(c,'#ffffff',.84)}"/><stop offset="1" stop-color="${mix(c,'#ffffff',.84)}"/></linearGradient></defs><rect x="-40" y="-40" width="280" height="280" fill="url(#b${id})"/><ellipse cx="100" cy="${SHY[k]||184}" rx="62" ry="6" fill="#000" opacity=".12"/>${garment(p,id)}</svg>`;
}

/* ---------- interface ---------- */
(function(){
  'use strict';
  // dessins des articles sans photo : <span class="art" data-art='{"kind":…,"color":…}'>
  function drawArt(root){
    (root||document).querySelectorAll('[data-art]').forEach(function(el){
      try{var p=JSON.parse(el.getAttribute('data-art'));var cls=el.getAttribute('data-cls')||'';el.outerHTML=artSvg(p,cls)}catch(e){}
    });
  }
  // thème clair / sombre
  function theme(t){if(t){document.documentElement.dataset.theme=t;try{localStorage.setItem('bnb.theme',t)}catch(e){}}
    document.querySelectorAll('[data-theme-set]').forEach(function(b){b.setAttribute('aria-pressed',String(document.documentElement.dataset.theme===b.dataset.themeSet))})}
  try{var t=localStorage.getItem('bnb.theme');if(t)document.documentElement.dataset.theme=t}catch(e){}
  document.addEventListener('click',function(e){
    var b=e.target.closest('[data-theme-set]');if(b){theme(b.dataset.themeSet);return}
    if(e.target.closest('[data-side]')){document.querySelector('.side')&&document.querySelector('.side').classList.toggle('open');var o=document.querySelector('.sov');if(o)o.hidden=!o.hidden;return}
    var c=e.target.closest('[data-confirm]');if(c&&!confirm(c.dataset.confirm)){e.preventDefault();return}
    var q=e.target.closest('[data-qty]');if(q){var inp=document.getElementById(q.dataset.qty);if(inp){var v=(parseInt(inp.value,10)||0)+parseInt(q.dataset.d,10),mx=parseInt(inp.max||'999999',10),mn=parseInt(inp.min||'0',10);inp.value=Math.max(mn,Math.min(mx,v));inp.dispatchEvent(new Event('change',{bubbles:true}))}e.preventDefault();return}
  });
  // listes déroulantes et cases qui envoient leur formulaire tout de suite
  document.addEventListener('change',function(e){var el=e.target;if(el.matches('[data-autosubmit]')&&el.form)el.form.requestSubmit?el.form.requestSubmit():el.form.submit()});
  // zones mises à jour en direct : <div data-poll="/url/" data-every="5">
  function poll(el){
    var url=el.dataset.poll,every=Math.max(2,parseInt(el.dataset.every||'5',10))*1000;
    setInterval(function(){if(document.hidden)return;fetch(url,{credentials:'same-origin',headers:{'X-Requested-With':'fetch'}}).then(function(r){return r.ok?r.text():null}).then(function(h){if(h!=null&&h!==el.dataset.last){el.dataset.last=h;el.innerHTML=h;drawArt(el);window.dispatchEvent(new CustomEvent('bnb:poll',{detail:el}))}}).catch(function(){})},every);
  }
  document.addEventListener('DOMContentLoaded',function(){
    drawArt();theme();
    document.querySelectorAll('[data-poll]').forEach(poll);
    var toast=document.querySelector('.toast');if(toast)setTimeout(function(){toast.classList.add('hide')},5200);
  });
  window.bnbDrawArt=drawArt;
})();
