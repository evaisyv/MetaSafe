/* Lisibilité des rubriques RCP et des profils. Aucun réseau et aucune inférence clinique. */
(function () {
  'use strict';
  const escape = (s, esc) => esc(String(s == null ? '' : s));
  const sections = ['4.3','4.4','4.8','4.5','4.6','4.2','5.2'];
  const safeLink = (url,esc) => /^https:\/\//.test(String(url||''))
    ? `<a target="_blank" rel="noopener noreferrer" class="underline text-sky-800 text-sm" href="${escape(url,esc)}">Ouvrir le RCP intégral de cette spécialité</a>` : '';
  function rows(data,esc){
    const review = data.revue_rcp;
    if (!review || !Array.isArray(review.rubriques)) return '';
    const missing=review.rubriques_manquantes||[];
    const quality = `<div class="rounded-lg border border-amber-200 bg-amber-50 p-3 my-3 text-sm">`+
      `<b>Vérification documentaire :</b> ${review.rubriques.length-missing.length}/${review.rubriques.length} rubriques accessibles.`+
      (missing.length?` Rubriques non récupérées : ${escape(missing.join(', '),esc)}.`:'')+
      (review.cache_perime?' <b>Attention : RCP provenant d’un cache périmé.</b>':'')+
      (review.catalogue_perime_ou_local?' <b>Catalogue local : vérifier sa date.</b>':'')+
      `<p class="text-xs mt-1">L’extraction est partielle et les rubriques visibles ne remplacent pas la lecture du document intégral.</p></div>`;
    return `<section id="rcpSectionReview" class="mt-4"><h3 class="font-semibold text-base">Revue des rubriques réglementaires</h3>${quality}`+
      review.rubriques.map(r=>{
       if(r.statut!=='presente')return `<div class="rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm mb-2"><b>${escape(r.code,esc)} — ${escape(r.titre,esc)} :</b> non récupérée, aucune conclusion possible.</div>`;
       return `<details class="rounded-lg border p-3 bg-white mb-2"><summary class="font-semibold cursor-pointer text-sm">${escape(r.code,esc)} — ${escape(r.titre,esc)} · extraits</summary>`+
        (r.extraits||[]).map(s=>`<p class="mt-3 border-l-2 border-slate-300 pl-3 text-sm">${escape(s,esc)}</p>`).join('')+
        (r.extraits_partiels?'<p class="text-xs text-amber-900 mt-2">Texte abrégé : d’autres précautions peuvent se trouver ailleurs dans cette rubrique.</p>':'')+'</details>';
      }).join('')+`<div class="mt-3">${safeLink(review.url,esc)}</div></section>`;
  }
  function enhanceSafety(data,esc){
    const target=document.getElementById('fusionRegulatorySafety');
    if(!target||!data?.revue_rcp)return;
    target.insertAdjacentHTML('beforeend',rows(data,esc));
  }
  function enhanceProfiles(data,esc){
    const target=document.getElementById('fusionRcpResult');
    if(!target||!data?.revue_rcp)return;
    const previous=target.querySelector('#rcpProfilesCoverage');
    if(previous)previous.remove();
    const div=document.createElement('div');div.id='rcpProfilesCoverage';div.className='mt-3';
    const review=data.revue_rcp;
    const group={
      grossesse:['4.3','4.6'],allaitement:['4.6'],renal:['4.2','4.4','5.2'],
      hepatique:['4.2','4.4','5.2'],age:['4.2','4.4','5.2'],enfant:['4.2','4.4','5.2']
    };
    const names={grossesse:'Grossesse',allaitement:'Allaitement',renal:'Fonction rénale',
      hepatique:'Fonction hépatique',age:'Sujet âgé',enfant:'Enfant'};
    const possible=new Set((review.rubriques||[]).filter(r=>r.statut==='presente').map(r=>r.code));
    div.innerHTML='<h4 class="font-semibold text-sm">Couverture des profils patients</h4>'+
      '<p class="text-xs text-slate-600 mb-2">Mention retrouvée ≠ recommandation complète. Aucune mention ≠ sécurité démontrée.</p>'+
      `<div class="grid sm:grid-cols-2 gap-2">${Object.keys(group).map(k=>{
        const sections=group[k], available=sections.filter(s=>possible.has(s));
        const mentions=(data.profils||{})[k]||[];
        const status= !available.length?'Sections non disponibles' : mentions.length?'Extrait(s) retrouvé(s)' : 'Aucune mention sélectionnée automatiquement';
        return `<div class="rounded-lg bg-slate-50 border p-2 text-xs"><b>${escape(names[k],esc)}</b><p>${escape(status,esc)}</p><p class="text-slate-500">Rubriques consultables : ${escape(available.join(', ')||'aucune',esc)}</p></div>`;
      }).join('')}</div>` +
      `<p class="mt-2 text-xs">${review.cache_perime?'RCP issu d’un cache périmé. ':''}${review.catalogue_perime_ou_local?'Catalogue local à dater. ':''}Vérifier la spécialité, la voie, la dose et le RCP officiel complet.</p>`;
    target.appendChild(div);
  }
  window.MetaSafeRcpReview=Object.freeze({enhanceSafety,enhanceProfiles});
})();
