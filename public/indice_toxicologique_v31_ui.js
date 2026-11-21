/* Lecture académique du criblage toxicologique : RCP entièrement facultatif. */
(function(){
 'use strict';
 const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const format=x=>Number(x).toLocaleString('fr-FR',{maximumFractionDigits:1});
 function renderSummary(d){
  const score=d?.indice_favorabilite_in_silico_100;
  const available=typeof score==='number'&&Number.isFinite(score);
  return `<section class="bg-white border border-slate-200 rounded-xl p-4 space-y-2" aria-label="Synthèse toxicologique expérimentale">
   <div class="flex flex-wrap justify-between items-center gap-3"><div><div class="font-bold">Criblage toxicologique · structure analysée</div><p class="text-xs text-slate-500">RCP non requis · indice de signaux ADMET-AI, non clinique</p></div>
   <div class="text-2xl font-bold">${available?`${format(score)} /100`:'Non calculé'}</div></div>
   <p class="text-xs text-slate-600">${available?`Couverture ${esc(d.couverture_ponderee_sur_100)} /100 points. 100 indique peu de signaux dans les seules tâches évaluées ; cela n’atteste jamais qu’une molécule est sûre.`:'Aucune prédiction ADMET-AI toxicologique exploitable dans ce rapport.'}</p>
   <button type="button" class="border border-teal-700 text-teal-800 rounded-lg px-3 py-2 text-xs font-semibold" data-metasafe-summary-tab="toxicite">Voir les prédictions détaillées</button>
  </section>`;
 }
 function render(d){
  if(!d||typeof d!=='object')return '<section class="border rounded-lg p-4 text-sm">Indice prédictif non disponible dans ce rapport.</section>';
  const score=d.indice_favorabilite_in_silico_100;
  const available=typeof score==='number'&&Number.isFinite(score);
  const cover=Number(d.couverture_ponderee_sur_100)||0;
  const lines=(Array.isArray(d.details)?d.details:[]).map(r=>{
   const valid=r.etat==='predit'&&r.sortie_modele!=null;
   const v=valid?Number(r.sortie_modele):null;
   const text=valid?`<span class="font-semibold">${esc(format(v))}</span> / 1 · ${v>=0.7?'signal à examiner':'sortie du modèle'}`:'Non disponible';
   return `<div class="border border-slate-200 rounded-lg bg-slate-50 p-3 text-sm"><div class="font-semibold">${esc(r.libelle||r.endpoint)}</div><p class="mt-1">${text}</p><p class="text-xs text-slate-500 mt-1">Poids de travail ${esc(r.poids)} /100 · ${esc(r.endpoint)}</p></div>`;
  }).join('');
  const alerts=(d.signaux_modeles_eleves||[]).map(x=>`<li>${esc(x.message)} (${esc(x.valeur)} / 1)</li>`).join('');
  const mets=(d.candidats_metaboliques_avec_motif||[]).map(x=>`<li><b>${esc(x.nom)}</b> : ${esc(x.motif)} — alerte structurale de règle (niveau ${esc(x.severite_regle)} /3), non une toxicité prédite in vivo.</li>`).join('');
  const coverageLabel=cover===100?'5 critères prédits':`${esc(d.endpoints_disponibles||0)} critère(s) sur ${esc(d.endpoints_possibles||5)}`;
  return `<section class="bg-white rounded-xl border border-slate-200 p-4 space-y-3" aria-label="Indice exploratoire de toxicologie">
    <div class="flex flex-wrap gap-2 justify-between items-center"><h3 class="font-bold text-lg text-slate-900">Indice expérimental de signaux toxicologiques</h3><span class="text-xs border border-slate-300 rounded-full px-3 py-1">Recherche · non clinique</span></div>
    ${available?`<div class="grid sm:grid-cols-[auto_1fr] gap-4 items-center"><div><div class="text-3xl font-bold text-slate-900">${format(score)} <span class="text-lg font-normal">/100</span></div><div class="text-xs text-slate-500">Favorabilité des sorties ADMET-AI</div></div><div class="text-sm text-slate-700">100 correspond à peu de signaux dans les <b>modèles évalués uniquement</b> ; ce n'est pas une probabilité d'innocuité, ni un score de sécurité humaine.</div></div>`:
     '<div class="bg-amber-50 border border-amber-200 rounded-lg p-3 text-sm"><b>Indice non disponible.</b> ADMET-AI n’a pas fourni de sortie toxicologique exploitable. Aucune note n’est inventée.</div>'}
    <div class="text-xs text-slate-700 bg-slate-50 rounded-lg p-3"><b>Couverture :</b> ${format(cover)} /100 points de modèles · ${coverageLabel}. <b>Niveau de preuve :</b> prédictions in silico, domaine d’applicabilité de cette structure non vérifié. <b>RCP :</b> facultatif (source clinique A+ après vérification de l'identité ; aucun bonus numérique).</div>
    ${alerts?`<div class="bg-amber-50 border-l-4 border-amber-400 p-3 text-sm"><b>Signaux des classifieurs à examiner</b><ul class="list-disc ml-5 mt-1">${alerts}</ul><p class="text-xs mt-1">Seuil interne d’affichage : 0,70. Aucun effet toxique humain n’est démontré par ce seuil.</p></div>`:''}
    ${mets?`<div class="border border-slate-200 rounded-lg p-3 text-sm"><b>Jusqu’à 3 candidats métaboliques à examiner</b><ul class="list-disc ml-5 mt-2">${mets}</ul><p class="text-xs text-slate-600 mt-2">Sélection par gravité du motif structural détecté, <b>pas</b> par abondance métabolique, vitesse de formation ou exposition. Ils ne modifient pas l’indice numérique sans confirmation.</p></div>`:''}
    <details class="border rounded-lg p-3"><summary class="font-medium cursor-pointer">Détails des cinq critères et pondérations</summary><div class="grid md:grid-cols-2 gap-2 mt-3">${lines}</div><p class="text-xs text-slate-500 mt-2">${esc(d.methodologie||'')}</p></details>
    <p class="text-xs text-slate-600">Les métabolites non confirmés et les risques liés à la dose ne sont pas notés automatiquement. La note ne peut pas être comparée entre molécules dont la couverture diffère. <b>Si ADMET-AI n'est pas installé, l’indice reste indisponible ; un RCP n’est jamais requis.</b></p>
   </section>`;
 }
 window.MetaSafeIndiceV31UI={render,renderSummary};
})();
