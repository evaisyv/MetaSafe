/* MetaSafe : récupération AUTOMATIQUE des RCP, sans saisie clinique manuelle. */
(function(){
'use strict';
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let seq=0;
let pending=null;
const names={evenements_cliniques:'Effets indésirables cliniques',contre_indications_precautions:'Contre-indications / précautions',interactions_cliniques:'Interactions',risque_cible_classe:'Cible / classe',selectivite:'Sélectivité',toxicite_predite:'Toxicité prédite'};
function link(url,description){
 if(typeof url!=='string'||!/^https:\/\/base-donnees-publique\.medicaments\.gouv\.fr\/medicament\/\d{8}\/extrait$/.test(url))return '';
 return `<a href="${esc(url)}" class="text-teal-800 underline" target="_blank" rel="noopener noreferrer">${esc(description)}</a>`;
}

function scoreBlockers(score){
 const numeric=score?.score_securite_100??score?.valeur;
 if(numeric!=null)return '';
 const rows=Array.isArray(score?.composantes)?score.composantes:[];
 const coverage=Math.max(0,Number(score?.couverture_pct)||0);
 const clinicalKeys=new Set(['evenements_cliniques','contre_indications_precautions','interactions_cliniques']);
 const clinical=rows.filter(r=>r.etat==='evalue'&&clinicalKeys.has(r.critere))
   .reduce((sum,r)=>sum+(Number(r.poids)||0),0);
 const eventReady=rows.some(r=>r.critere==='evenements_cliniques'&&r.etat==='evalue');
 const critical=['alerte_reglementaire_critique','contre_indication_ou_interaction_applicable'].includes(score?.statut);
 const scenario=score?.scenario;
 const checks=[
  ['Couverture clinique',clinical,55]
 ];
 const list=checks.map(c=>
  '<li>'+esc(c[0])+' : <strong>'+esc(c[1])+' / '+esc(c[2])+' points requis</strong> — '+(c[1]>=c[2]?'condition atteinte':'condition non atteinte')+'</li>'
 ).join('');
 const missing=rows.filter(r=>r.etat!=='evalue');
 const explanations=missing.slice(0,6).map(r=>{
   const labels={evenements_cliniques:'Effets indésirables',contre_indications_precautions:'Précautions / CI',interactions_cliniques:'Interactions',
     risque_cible_classe:'Cible / classe',selectivite:'Sélectivité',toxicite_predite:'Toxicité prédite'};
   const problem=score?.raisons_non_evaluees?.[r.critere]||score?.erreurs_par_critere?.[r.critere]||
     'Aucune preuve qualifiée disponible pour ce critère.';
   return '<li><strong>'+esc(labels[r.critere]||r.critere)+'</strong> : '+esc(problem)+'</li>';
 }).join('');
 const criticalText=critical?'<p class="font-semibold text-red-800">Alerte réglementaire ou contre-indication applicable : le barème masque volontairement le score.</p>':'';
 const scenarioText=scenario==='C'?'<p>Scénario C : une cible renseignée ne suffit pas pour attribuer un score clinique moléculaire.</p>':'';
 return '<div class="border-l-4 border-amber-400 bg-amber-50 p-3 text-sm space-y-2" data-score-blockers>'+
  '<strong>Pourquoi aucun indice partiel ne s’affiche</strong>'+
  criticalText+scenarioText+
  '<ul class="list-disc pl-5 space-y-1">'+list+
  '<li>Effet indésirable clinique qualifié : <strong>'+(eventReady?'oui':'non')+'</strong> — obligatoire.</li></ul>'+
  (explanations?'<details class="text-xs"><summary class="cursor-pointer font-medium">Voir les critères manquants</summary><ul class="list-disc pl-5 mt-2 space-y-1">'+explanations+'</ul></details>':'')+
  '<p class="text-xs">L’indice reste masqué si les preuves cliniques minimales manquent ou si une alerte prioritaire s’applique. Cela ne signifie pas que le médicament est sûr ou dangereux.</p>'+
  '</div>';
}

function scoreBox(score){
 const numeric=score?.score_securite_100??score?.valeur;
 const favorable=score?.score_sur_couverture_points;
 const evaluatedMax=score?.score_sur_couverture_max;
 const hasPartial=favorable!=null&&evaluatedMax!=null&&Number(evaluatedMax)>0&&
   ["direct_documente","extrapole_analogue"].includes(score?.statut);
 const fmt=n=>Number(n).toLocaleString("fr-FR",{maximumFractionDigits:2});
 const headline=hasPartial?`${fmt(favorable)} / ${fmt(evaluatedMax)} points évalués`:
   (numeric==null?"Indice non déterminable":`${fmt(numeric)} / 100`);
 const cover=Number(score?.couverture_pct||0);
 const rows=score?.composantes||[];
 const items=rows.length?rows.map(r=>`<div class="border rounded-lg p-2 text-xs bg-slate-50"><b>${esc(names[r.critere]||r.critere)}</b> · ${esc(r.poids)} points
   <p class="mt-1">${r.etat==='evalue'?`${esc(r.points_favorables)} / ${esc(r.poids)} points favorables · Indice de risque ${esc(r.risque)}`:'Non évalué — aucun point attribué'}</p>
   ${r.etat!=='evalue'&&score?.raisons_non_evaluees?.[r.critere]?`<p class="text-amber-800 mt-1">${esc(score.raisons_non_evaluees[r.critere])}</p>`:''}
   ${r.etat==='evalue'?`<p class="text-slate-600 mt-1">${esc(r.source||'')} · ${esc(r.preuve||'')}</p>`:''}</div>`).join(''):'<p class="text-sm text-slate-500">Aucune composante qualifiée.</p>';
 return `<div class="border border-slate-200 rounded-xl p-4 space-y-3">
  <h3 class="font-bold">Indice de sécurité documentaire · barème universitaire</h3>
  <div class="text-2xl font-bold">${headline}</div>
  ${hasPartial?`<p class="text-xs text-amber-900">Indice partiel documentaire : le dénominateur correspond seulement aux critères évalués. Les ${fmt(100-Number(evaluatedMax))} points non documentés ne valent pas zéro et ne sont pas classés comme sûrs. Ce résultat n’est pas comparable à une fraction de couverture différente. Le barème peut retenir des risques de surdosage ou propres à certaines populations : cette fraction ne décrit pas la sécurité à dose thérapeutique.</p>`:""}
  <div class="text-xs text-slate-600">Couverture : ${cover}/100 points · Qualité des preuves : ${esc(score?.qualite_preuves_pct??'non mesurée')} /100 · Statut : ${esc(score?.statut||'en attente')}</div>
  <p class="text-sm">${esc(score?.message||'')}</p>
  ${scoreBlockers(score)}
  <div class="grid sm:grid-cols-2 lg:grid-cols-3 gap-2">${items}</div>
  <p class="text-xs text-slate-500">Indice construit par le projet, non calibré cliniquement. Une absence de signal ne prouve pas l’innocuité. Un score partiel n’est pas comparable à un score complet.</p>
 </div>`;
}
function rcpResult(res){
 const rcp=res.rcp;
 if(!rcp){
  const details=(res.diagnostic||[]).join(' · ');
  return `<div class="rounded-xl border border-amber-200 bg-amber-50 p-3 text-sm text-amber-950"><b>RCP non exploitable automatiquement</b><p>${esc(res.message||'Le service n’a pas fourni de document fiable.')}</p><p class="text-xs mt-1">${esc(details)}</p><p class="text-xs mt-2">Le RCP est facultatif et son absence ne bloque pas l’indice prédictif affiché plus haut. Il ne s’agit pas d’une preuve d’innocuité.</p></div>`;
 }
 const mode=res.scenario_clinique==='A'?'Source clinique DIRECTE (RCP de la molécule étudiée)':'ESTIMATION sur un ANALOGUE (pas de RCP direct exploitable)';
 const change=res.scenario_clinique==='A'&&['B','C','partiel'].includes(res.scenarios_precedents)
  ?'<p class="rounded bg-teal-50 text-teal-900 p-2 text-sm"><b>Correction de classement :</b> le nom saisi correspond à une spécialité BDPM identifiée. Les données cliniques viennent de son propre RCP, pas de l’analogue ChEMBL. Le mécanisme pharmacologique reste à vérifier séparément.</p>':'';
 const sources=(rcp.extraits||[]).map(e=>`<li><b>§ ${esc(e.rubrique)}</b> — ${esc(e.element)} : <span class="text-slate-600">${esc(e.extrait)}</span></li>`).join('');
 return `<div class="space-y-3">
  ${change}
  <div class="border rounded-xl p-3 space-y-1 text-sm"><b>RCP français retrouvé automatiquement</b><p>${esc(rcp.specialite||'')}</p>
   <p class="text-xs text-slate-600">${esc(mode)} · CIS ${esc(rcp.cis)} · Mise à jour RCP ${esc(rcp.mise_a_jour||'non précisée')}</p>
   ${link(rcp.url,'Ouvrir le RCP sur la BDPM')}<p class="text-xs text-amber-900">${esc(rcp.limites||'')}</p></div>
  ${rcp.extrait_51?`<details class="border rounded-lg p-3 text-sm"><summary class="cursor-pointer font-medium">Mécanisme pharmacologique — RCP §5.1</summary><p class="text-xs mt-2 text-slate-700 whitespace-pre-wrap">${esc(rcp.extrait_51)}</p></details>`:''}
  <p class="rounded-lg border border-teal-200 bg-teal-50 p-3 text-xs"><b>RCP = documentation clinique facultative.</b> Les éléments ci-dessus complètent les prédictions : ils ne conditionnent pas et ne majorent pas l’indice in silico. ${res.scenario_clinique === "A" ? "RCP BDPM disponible : source documentaire de niveau A+ après confirmation de la concordance avec la structure exacte." : "Document de l’analogue : preuve indirecte, sans classement A+ pour la molécule étudiée."}</p>
  <details class="border rounded-lg p-3 text-sm"><summary class="cursor-pointer font-medium">Voir les preuves extraites des rubriques 4.3 / 4.4 / 4.5 / 4.8</summary>
   <ul class="list-disc pl-5 space-y-2 text-xs mt-3">${sources||'<li>Aucun terme suffisamment fiable extrait</li>'}</ul></details>
  ${res.scenario_clinique==='B'?'<p class="text-xs text-amber-900">Attention : l’indice est extrapolé d’un analogue à ≥70 %, pas une sécurité démontrée de la molécule recherchée.</p>':''}
 </div>`;
}
async function analyze(d, id, token){
 const node=document.getElementById(id);
 if(!node||token!==seq)return;
 const candidate=d.scenario==='B'?d.donnees_analogue_reference:null;
 const ref=d.analogue_reference||{};
 const name=d.saisie_nom||d.molecule_etudiee?.nom||'';
 if(!name||name.startsWith('SMILES:')){
  node.innerHTML='<p class="text-sm text-amber-900">RCP facultatif : aucun nom de substance confirmé pour rechercher une spécialité avec fiabilité. Les prédictions de la structure restent disponibles.</p>';
  return;
 }
 if(pending)pending.abort();
 const controller=new AbortController();pending=controller;
 const timer=setTimeout(()=>controller.abort(),110000);
 try{
  const response=await fetch('/api/pharma-safety/score-automatique-rcp',{
   method:'POST',headers:{'Content-Type':'application/json'},signal:controller.signal,
   body:JSON.stringify({name,scenario:d.scenario,smiles:d.structure_analysee||'',reference_name:candidate?.nom||'',
      reference_id:ref.id||candidate?.id||'',similarity_pct:d.scenario==='B'?ref.similarite_pct:null})});
  const result=await response.json();
  if(!response.ok)throw new Error(typeof result.detail==='string'?result.detail:'Erreur du service de score');
  if(token===seq&&document.getElementById(id)){
    node.innerHTML=rcpResult(result);
    if(result.scenario_clinique==='A' && ['B','C','partiel'].includes(result.scenarios_precedents)){
      const root=node.closest('div.space-y-4');
      const banner=root?.firstElementChild;
      const title=banner?.querySelector('strong');
      const text=banner?.querySelector('p');
      if(title)title.textContent='A — Molécule documentée (RCP français)';
      root?.querySelectorAll('h3').forEach(h=>{
        if(h.textContent.startsWith('Autres médicaments agissant sur la même cible'))h.textContent='Comparateurs ChEMBL — cible de l’analogue non confirmée pour cette molécule';
        if(h.textContent.startsWith('Analogue de référence'))h.textContent='Analogue structural exploratoire (mécanisme non transféré)';
      });
      if(text)text.textContent='RCP de la molécule elle-même retrouvé : scénario A pour la preuve clinique. Les mécanismes ou analogues proposés auparavant par ChEMBL restent à vérifier séparément; ils ne deviennent pas des données directes.';
    }
  }
 }catch(e){
  if(token===seq&&document.getElementById(id))node.innerHTML=`<p class="text-sm text-amber-900 border rounded-lg p-3">Récupération du RCP indisponible : ${esc(e.name==='AbortError'?'Délai de 60 secondes dépassé':String(e.message||e).slice(0,200))}. Les données manquantes restent non évaluées.</p>`;
 }finally{clearTimeout(timer);if(pending===controller)pending=null;}
}
function render(d){
 const token=++seq;const id='metaAutoRcpScore'+token;
 setTimeout(()=>analyze(d,id,token),0);
 return `<section class="space-y-3" id="${id}" aria-live="polite"><div class="rounded-xl border border-sky-200 bg-sky-50 p-3 text-sm"><b>Recherche automatique du RCP en cours…</b><p>Identification de la spécialité, extraction des données cliniques et calcul de notre score. Aucune saisie manuelle nécessaire.</p></div></section>`;
}
window.MetaSafeScoreCliniqueUI={render};
})();

/* MetaSafe score auto cible/ADMET V4 */

/* MetaSafe diagnostic couverture score v1 */

/* MetaSafe : affichage points favorables sur couverture v1 */
