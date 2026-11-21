/* MetaSafe : module indépendant de sécurité comparative, sans incidence sur l'ADMET. */
(function(){
 'use strict';
 let serial=0;
 let controller=null;
 const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const label=(val, fallback='Non documenté')=>esc(val || fallback);
 const src=(url,text)=>{
   if(typeof url!=='string'||!/^https:\/\/([\w.-]+)(\/[\w%/.?=&+#;,:()@~!*-]*)?$/.test(url))return '';
   return `<a class="text-teal-800 underline" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(text)}</a>`;
 };
 function message(title,body,tone='amber'){
   const color=tone==='teal'?'border-teal-200 bg-teal-50 text-teal-950':'border-amber-200 bg-amber-50 text-amber-950';
   return `<div class="border ${color} rounded-xl p-3 text-sm"><strong>${esc(title)}</strong><p class="mt-1">${esc(body)}</p></div>`;
 }
 function mechanisms(items){
   if(!items||!items.length)return '<p class="text-sm text-slate-500">Aucun mécanisme curaté disponible.</p>';
   return `<div class="grid md:grid-cols-2 gap-3">${items.map(m=>`<article class="rounded-lg border bg-slate-50 p-3 text-sm"><b>${label(m.cible)}</b><p>${label(m.action,'Action non précisée')} · ${label(m.mecanisme)}</p><p class="text-xs text-slate-600 mt-1">${label(m.origine)}${m.cible_id?' · '+esc(m.cible_id):''}</p>${(m.references||[]).map((r,i)=>src(r,'Réf. '+(i+1))).join(' · ')}</article>`).join('')}</div>`;
 }
 function medication(obj, similarity){
   const w=obj.alertes||[], ddi=obj.interactions||{}, bio=obj.selectivite||{};
   const boxLink=src(obj.url,'Fiche ChEMBL');
   const warn=w.length?`<details class="mt-2"><summary class="cursor-pointer text-red-800 font-semibold">${w.length} signalement(s) de sécurité dans ChEMBL</summary>${w.map(x=>`<p class="text-xs mt-2 border-l-2 border-red-300 pl-2"><b>${label(x.type)}</b> · ${label(x.classe,'Classe non précisée')}<span class="block">${label(x.description,'Description non renseignée')}</span>${label(x.pays,'Zone non précisée')}</p>`).join('')}</details>`:'<p class="text-xs text-slate-600 mt-1">Aucun signalement récupéré dans cette requête ChEMBL ≠ innocuité.</p>';
   const ddiText=ddi.etat==='paires_documentees'?`${ddi.total_paires_indexees} paires DDInter indexées (${Object.entries(ddi.niveaux||{}).map(([k,v])=>k+' : '+v).join(' · ')})`:
     (ddi.message||'Interactions non documentées dans ce module');
   const activity=Object.keys(bio).length?`<p class="text-xs mt-2">Mesures ChEMBL (non comparables sans contrôle des essais) : ${((bio.sur_cible||[]).length)} sur cible · ${(bio.autres_cibles||[]).length} autres cibles. Aucun ratio de sélectivité automatique.</p>`:'';
   return `<article class="rounded-xl border border-slate-200 p-3 bg-white"><div class="flex flex-col sm:flex-row gap-3"><div class="w-full sm:w-28 flex-none">${obj.smiles?`<img loading="lazy" class="w-full h-24 object-contain bg-white border rounded" alt="Structure 2D de ${esc(obj.nom)}" src="/api/structure?smiles=${encodeURIComponent(obj.smiles)}"/>`:''}</div><div class="flex-1 min-w-0"><div class="font-semibold">${label(obj.nom)} ${similarity!=null?`<span class="text-sm text-teal-800">(${Number(similarity).toLocaleString('fr-FR',{maximumFractionDigits:1})} %)</span>`:''}</div><p class="text-xs text-slate-500">${label(obj.id)} · Phase maximale ChEMBL : ${label(obj.max_phase,'non renseignée')} · ${boxLink}</p>${obj.action?`<p class="text-xs">Action sur la cible : ${esc(obj.action)}</p>`:''}${warn}<p class="text-xs mt-2"><b>Interactions :</b> ${esc(ddiText)}</p>${activity}</div></div></article>`;
 }
 function renderResult(d){
   const msgs=(d.mises_en_garde||[]).map(x=>message('Limite',x)).join('');
   const info=d.scenario==='A'?['A — Molécule documentée','Mécanisme curaté pour une structure exactement reconnue par ChEMBL. Commercialisation actuelle à vérifier.']:
      d.scenario==='B'?['B — Analogie structurale ≥ 70 %','Les cibles et risques de l’analogue sont des hypothèses pour la structure étudiée, pas des propriétés démontrées.']:
      d.scenario==='C'?['C — Pas d’analogue mécanistique exploitable','Tu peux indiquer une cible pharmacologique supposée pour comparer des médicaments agissant sur elle.']:
      d.scenario==='partiel'?['Molécule reconnue · mécanisme momentanément indisponible','La fiche chimique a été retrouvée, mais les mécanismes n’ont pas pu être vérifiés dans cette requête.']:
      ['Source indisponible','La recherche ChEMBL a échoué. Cela ne signifie PAS que la molécule est inconnue. Réessaie avec le nom ou la cible, après vérification de la connexion.'];
   const sim=(d.analogues||[]).map(x=>`<div class="border p-2 rounded-lg text-xs"><b>${label(x.nom)}</b> · <b>${label(x.similarite_pct)} %</b><p>${x.mecanismes_documentes?'Mécanisme curaté trouvé':'Pas de mécanisme curaté retrouvé'}</p><p>${src(x.url,'ChEMBL')} · ${esc(x.methode_similarite)}</p></div>`).join('');
   const scores=d.score||{}, vals=scores.dimensions||{};
   const scoreView=window.MetaSafeScoreCliniqueUI?window.MetaSafeScoreCliniqueUI.render(d):'<section>Module de score absent</section>';
   const ref=d.donnees_analogue_reference||d.molecule_etudiee;
   const analogues=(d.analogues||[]).length?`<details class="border rounded-xl p-3"><summary class="cursor-pointer font-semibold">Tous les analogues ≥ 70 % retrouvés (${d.analogues.length})</summary><div class="grid sm:grid-cols-2 lg:grid-cols-3 gap-2 mt-3">${sim}</div></details>`:'';
   const comps=(d.comparateurs||[]).length?`<div class="grid md:grid-cols-2 gap-3">${d.comparateurs.map(x=>medication(x,null)).join('')}</div>`:'<p class="text-sm text-slate-500">Aucun comparateur avec mécanisme concordant retrouvé dans la page ChEMBL consultée ; cela ne prouve pas leur absence.</p>';
   const candidate=(d.candidats_cible||[]).length?`<div class="text-xs rounded-xl border p-3">Cibles approchantes à vérifier : ${(d.candidats_cible||[]).map(x=>`${src(x.url,x.nom+' ('+x.id+')')}${x.exact?' · identité exacte':''}`).join(' ; ')}.</div>`:'';
   return `<div class="space-y-4">
     ${message(info[0],info[1],d.scenario==='A'?'teal':'amber')}
     ${d.erreur?message('Diagnostic de connexion',d.erreur):''}
     ${msgs}
     ${d.commercialisation?`<p class="text-xs text-slate-600">${esc(d.commercialisation)}</p>`:''}
     <section class="space-y-2"><h3 class="font-semibold">Cible et mécanisme biologique</h3>${mechanisms(d.mécanismes)}</section>
     ${d.analogue_reference?`<section class="space-y-2"><h3 class="font-semibold">Analogue de référence (mécanisme documenté)</h3><p class="text-xs text-amber-900">Cette structure n’est PAS celle de la recherche : transfert de mécanisme non démontré.</p>${ref?medication(ref,d.analogue_reference.similarite_pct):''}</section>`:d.molecule_etudiee?`<section class="space-y-2"><h3 class="font-semibold">Données de la molécule exacte</h3>${medication(d.molecule_etudiee,null)}</section>`:''}
     ${analogues}${candidate}
     <section class="space-y-2"><h3 class="font-semibold">Autres médicaments agissant sur la même cible${d.scenario==='C'?' (cible fournie)':''}</h3>${comps}</section>
     ${scoreView}
     <p class="text-xs text-slate-500">Sources : ${src('https://www.ebi.ac.uk/chembl/','ChEMBL')} ; base DDInter locale si disponible. Le mécanisme biologique, les effets hors cible, les interactions et la commercialisation réelle nécessitent des vérifications indépendantes. Outil exploratoire non clinique.</p>
   </div>`;
 }
 async function run(d, target, action){
   const current=++serial;
   if(controller)controller.abort();
   controller=new AbortController();
   const dest=document.getElementById('pharmaSafetyResult');
   if(!dest)return;
   dest.innerHTML=message('Recherche en cours','Identification structurelle, mécanismes curatés et analogues ≥ 70 %…');
   const deadline=setTimeout(()=>controller.abort(),105000);
   try{
     const resp=await fetch('/api/pharma-safety/analyze',{method:'POST',headers:{'Content-Type':'application/json'},
       body:JSON.stringify({smiles:d.identite?.smiles||'', name:d.nom||'', target:target||'',action:action||''}),
       signal:controller.signal});
     const result=await resp.json();
     if(current!==serial||!document.getElementById('pharmaSafetyResult'))return;
     if(!resp.ok)throw new Error(result.detail||'Erreur du moteur pharmacologique');
     dest.innerHTML=renderResult(result);
   }catch(error){
     if(current!==serial)return;
     dest.innerHTML=message('Analyse non disponible',error.name==='AbortError'?'Délai de recherche atteint. Réessaie ultérieurement.':String(error.message||error).slice(0,250));
   }finally{clearTimeout(deadline);}
 }
 function mount(d){
   ++serial;
   if(controller)controller.abort();
   const nav=document.querySelector('.fusion-tabs');
   const out=document.getElementById('out');
   if(!nav||!out||!d?.identite?.smiles)return;
   if(!document.getElementById('fusion-tab-pharma-security')){
     const tab=document.createElement('button');
     tab.type='button';tab.id='fusion-tab-pharma-security';tab.className='fusion-tab';
     tab.dataset.fusionTab='pharma-security';tab.setAttribute('role','tab');
     tab.setAttribute('aria-controls','fusion-pane-pharma-security');tab.setAttribute('aria-selected','false');
     tab.textContent='Sécurité & analogues';
     const ref=nav.querySelector('[data-fusion-tab="toxicite"]');
     nav.insertBefore(tab,ref||null);
     tab.addEventListener('click',()=>{
       if(typeof window.fusionSelectTab==='function')window.fusionSelectTab('pharma-security');
       else {
         out.querySelectorAll('.fusion-pane').forEach(p=>p.hidden=p.id!=='fusion-pane-pharma-security');
         nav.querySelectorAll('[data-fusion-tab]').forEach(b=>b.setAttribute('aria-selected',String(b===tab)));
       }
     });
   }
   const pane=document.createElement('section');
   pane.className='fusion-pane';pane.id='fusion-pane-pharma-security';
   pane.setAttribute('role','tabpanel');pane.setAttribute('aria-labelledby','fusion-tab-pharma-security');pane.hidden=true;
   pane.innerHTML=`<section class="bg-white rounded-2xl border border-slate-200 shadow-sm p-5 space-y-4">
    <h2 class="font-bold text-lg">🧬 Sécurité pharmacologique & analogues</h2>
    <p class="text-sm text-slate-600">Trois voies : A · mécanisme documenté de la structure exacte ; B · analogue documenté à ≥ 70 % ; C · cible renseignée par l’utilisateur. Le seuil de similarité ne confirme ni la cible ni la sécurité.</p>
    <form id="pharmaSafetyForm" class="flex flex-col lg:flex-row gap-2 items-end border rounded-xl p-3 bg-slate-50">
      <label class="flex-1 w-full text-sm font-semibold">Cible supposée (facultative)<input id="pharmaSafetyTarget" type="text" maxlength="120" placeholder="Nom exact ou ID ChEMBL de la cible" class="w-full border rounded-lg px-3 py-2 mt-1 font-normal"/></label>
      <label class="w-full lg:w-44 text-sm font-semibold">Action (si connue)<select id="pharmaSafetyAction" class="w-full border rounded-lg px-2 py-2 mt-1 font-normal"><option value="">Non précisée</option><option value="INHIBITOR">Inhibiteur</option><option value="AGONIST">Agoniste</option><option value="ANTAGONIST">Antagoniste</option><option value="BLOCKER">Bloqueur</option><option value="MODULATOR">Modulateur</option></select></label>
      <button type="submit" class="bg-teal-700 hover:bg-teal-800 text-white rounded-lg px-4 py-2 text-sm font-semibold">Analyser / préciser la cible</button>
    </form>
    <p class="text-xs text-amber-900">Confidentialité : la structure SMILES est transmise aux serveurs ChEMBL. Ne pas envoyer de composé confidentiel sans autorisation.</p>
    <div id="indiceToxicologiqueV31Result">${window.MetaSafeIndiceV31UI ? window.MetaSafeIndiceV31UI.render(d.indice_toxicologique_v31) : "Indice prédictif indisponible."}</div>
    <div id="pharmaSafetyResult" aria-live="polite" class="space-y-4">Chargement de l’analyse…</div>
   </section>`;
   out.appendChild(pane);
   const form=pane.querySelector('#pharmaSafetyForm');
   form.addEventListener('submit',ev=>{
     ev.preventDefault();
     void run(d,pane.querySelector('#pharmaSafetyTarget').value.trim(),pane.querySelector('#pharmaSafetyAction').value);
   });
   void run(d,'','');
 }
 window.MetaSafePharmaSafety={mount};
})();
