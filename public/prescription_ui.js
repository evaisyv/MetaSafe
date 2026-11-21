/* Module pédagogique indépendant — ne certifie jamais une ordonnance. */
(() => {
  'use strict';
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const style = {
    contre_indication:['bg-red-50 border-red-300 text-red-900','Contre-indication documentée'],
    doublon:['bg-amber-50 border-amber-300 text-amber-900','Doublon de substance possible'],
    deconseillee:['bg-orange-50 border-orange-300 text-orange-900','Association à éviter / déconseillée'],
    precaution:['bg-amber-50 border-amber-300 text-amber-900','Précaution d’emploi'],
    prise_en_compte:['bg-blue-50 border-blue-300 text-blue-900','Association à prendre en compte'],
    surveillance_rcp:['bg-amber-50 border-amber-300 text-amber-900','Surveillance clinique mentionnée dans le RCP'],
    conditionnelle:['bg-amber-50 border-amber-300 text-amber-900','Vérification de la voie nécessaire'],
    mention_rcp:['bg-sky-50 border-sky-200 text-sky-900','Mention RCP non classée'],
    non_evaluee:['bg-slate-50 border-slate-200 text-slate-700','Interaction non évaluée']
  };
  let rows = [], requestId = 0;
  let lastAnalysedMeds = []; let cypRequestId = 0;
  const target = selector => document.querySelector(selector);
  const link = s => s && /^https:\/\//i.test(s) ? esc(s) : '#';

  function html(current) {
    rows = [{nom: String(current || '').slice(0,120), voie:'non_precisee'}, {nom:'',voie:'non_precisee'}];
    return `<section class="bg-white rounded-2xl border border-slate-200 shadow-sm p-5" id="ordonnanceSimulation">
      <div class="flex gap-3 items-center mb-3"><span class="w-9 h-9 rounded-xl bg-teal-700 grid place-content-center text-white">💊</span><div><h2 class="font-bold text-lg">Simulation d’ordonnance</h2><p class="text-xs text-slate-500">Comparer les associations de 2 à 8 médicaments · usage pédagogique</p></div></div>
      <p class="text-sm text-slate-600 mb-3">Ajoute les médicaments d’une ordonnance fictive. Les interactions documentées ressortent en premier. Les autres associations restent marquées « non évaluées », jamais « sans risque ».</p>
      <form id="ordonnanceForm" class="space-y-3">
        <div id="ordonnanceLignes" class="space-y-2"></div>
        <div class="flex flex-wrap gap-2 justify-between items-center">
          <button type="button" id="ordonnanceAjouter" class="rounded-lg border border-slate-300 px-3 py-2 font-semibold text-sm hover:bg-slate-50">+ Ajouter un médicament</button>
          <button type="submit" id="ordonnanceAnalyser" class="rounded-lg bg-teal-700 text-white px-4 py-2 font-semibold text-sm hover:bg-teal-800">Analyser l’ordonnance</button>
        </div>
      </form>
      <p class="text-xs text-amber-900 bg-amber-50 border border-amber-200 rounded-lg p-3 mt-4">⚠ Démonstrateur non certifié. Les RCP sont interrogés pour chaque médicament, mais les données et l’extraction automatisée ne garantissent aucune exhaustivité. Les RCP sont propres aux spécialités, doses et voies. Ne pas utiliser pour valider une vraie ordonnance ou modifier un traitement.</p>
      <div id="ordonnanceResultat" class="mt-4" aria-live="polite"></div>
    </section>`;
  }

  function draw() {
    const holder=target('#ordonnanceLignes'); if(!holder)return;
    holder.innerHTML=rows.map((r,i)=>`<div class="grid sm:grid-cols-[1fr_190px_auto] gap-2 items-center bg-slate-50 border rounded-xl p-2" data-ord-index="${i}">
       <label class="text-xs font-semibold text-slate-600">Médicament ${i+1}
         <input data-ord-name="${i}" type="text" value="${esc(r.nom)}" maxlength="120" autocomplete="off" placeholder="Ex. atorvastatine, paracétamol…" class="mt-1 w-full bg-white border border-slate-300 rounded-lg px-3 py-2 text-sm" />
       </label>
       <label class="text-xs font-semibold text-slate-600">Voie
         <select data-ord-route="${i}" class="mt-1 w-full bg-white border border-slate-300 rounded-lg px-2 py-2 text-sm">
         ${[['non_precisee','Non précisée'],['orale','Orale'],['injectable','Injectable'],['cutanee','Cutanée'],['autre','Autre']].map(([key,label])=>`<option value="${key}" ${r.voie===key?'selected':''}>${label}</option>`).join('')}
         </select>
       </label>
       <button type="button" data-ord-remove="${i}" aria-label="Retirer le médicament ${i+1}" class="border rounded-lg px-3 py-2 text-slate-600" ${rows.length<=2?'disabled':''}>✕</button>
      </div>`).join('');
    const add=target('#ordonnanceAjouter');if(add)add.disabled=rows.length>=8;
  }

  function sources(item) {
    return (item.sources||[]).map(s=>`<a target="_blank" rel="noopener noreferrer" href="${link(s.url)}" class="text-xs underline text-sky-800 mr-3">${esc(s.nom||'Source primaire')}</a>`).join('');
  }

  // DDInter : signaux externes distincts des classifications officielles RCP.
  function renderDDInter(item) {
    const hits = Array.isArray(item.ddinter) ? item.ddinter : [];
    if (!hits.length) {
      if (item.ddinter_identite === 'non_verifiee') {
        return `<p class="text-xs mt-3 border-t pt-2 text-slate-700">DDInter : recherche non effectuée, car les deux compositions n’ont pas été identifiées de manière suffisamment fiable.</p>`;
      }
      return `<p class="text-xs mt-3 border-t pt-2 text-slate-700">DDInter : aucun signal retrouvé dans la base locale pour les substances identifiées. Cela ne signifie pas absence d’interaction.</p>`;
    }
    const severity = {Major:'Majeure', Moderate:'Modérée', Minor:'Mineure', Unknown:'Inconnue'};
    return `<section class="mt-3 rounded-lg border border-indigo-200 bg-indigo-50 p-3 text-slate-800">
      <div class="font-semibold text-sm">📚 DDInter — ${hits.length} signal(s) documentaire(s)</div>
      <p class="text-xs mt-1">Base scientifique complémentaire, non réglementaire. La gravité DDInter n’est pas une classification française ni une contre-indication automatique. Vérifier le RCP et le contexte clinique.</p>
      ${hits.map(hit => `<div class="mt-2 bg-white rounded-lg border border-indigo-100 p-2 text-xs">
        <div class="font-semibold">${esc((hit.substances||[]).join(' + '))} · ${esc(severity[hit.niveau_ddinter]||hit.libelle_gravite||'Non renseignée')} (DDInter)</div>
        ${hit.identifiants?.length ? `<p class="mt-1">Identifiants : ${esc(hit.identifiants.join(' / '))}</p>` : ''}
        ${hit.fichiers_source?.length ? `<p class="mt-1">Fichiers sources : ${esc(hit.fichiers_source.join(', '))}</p>` : ''}
        <p class="mt-1">${esc(hit.interpretation||'Signal DDInter à vérifier dans les sources officielles.')}</p>
      </div>`).join('')}
    </section>`;
  }

  function renderPairs(data){
    const list=(data.paires||[]).map(item=>{
      const meta=style[item.niveau]||style.non_evaluee;
      const mentions=(item.rcp_mentions||[]);
      return `<article class="rounded-xl border p-4 ${meta[0]}">
        <div class="flex justify-between items-start gap-2 flex-wrap"><b>${esc(item.a)} + ${esc(item.b)}</b><span class="text-xs font-bold rounded-md bg-white/75 px-2 py-1">${esc(meta[1])}</span></div>
        <h3 class="font-semibold mt-2 text-sm">${esc(item.titre)}</h3>
        <p class="text-sm mt-1">${esc(item.detail)}</p>
        ${item.preuve && item.niveau!=='non_evaluee' ? `<p class="text-xs mt-2"><b>Preuve :</b> ${esc(item.preuve)}</p>` : ''}
        ${item.mecanisme && item.niveau!=='non_evaluee' ? `<p class="text-xs mt-1"><b>Mécanisme :</b> ${esc(item.mecanisme)}</p>` : ''}
        ${item.substances_impliquees?.length ? `<p class="text-xs mt-2"><b>Substances identifiées :</b> ${esc(item.substances_impliquees.join(' + '))}</p>` : ''}
        ${item.evaluation_documentaire==='couverture_incomplete' ? `<p class="text-xs mt-2 font-semibold">⚠ Au moins une rubrique RCP 4.5 inaccessible : vérification incomplète.</p>` : ''}
        ${sources(item)}
        ${renderDDInter(item)}
        ${mentions.length ? `<details class="mt-3 bg-white/80 rounded-lg border p-3"><summary class="cursor-pointer text-sm font-semibold">${mentions.length} mention(s) retrouvée(s) dans les RCP</summary>
          ${mentions.map(m=>`<div class="mt-3 text-xs border-t pt-2"><p class="font-semibold">${esc(m.specialite||'Spécialité consultée')} — rubrique 4.5</p><p class="mt-1 font-semibold">${m.type_correspondance==='classe'?'Correspondance de classe : ':'Substance repérée : '}${esc(m.terme_reperé||'')}</p>${m.categorie_dans_rcp?`<p class="mt-1">Sous-rubrique du RCP : ${esc(m.categorie_dans_rcp)}</p>`:''}<p class="mt-1">${esc(m.extrait)}</p><p class="mt-1">${esc(m.interpretation||'')}</p><a href="${link(m.url)}" target="_blank" rel="noopener noreferrer" class="underline text-sky-800">Vérifier le RCP officiel</a></div>`).join('')}</details>` : ''}
      </article>`;
    }).join('');
    const cov=(data.couverture||[]);
    const good=cov.filter(x=>x.status==='trouve').length;
    const with45=cov.filter(x=>x.rubrique45===true).length;
    const fully=(data.nb_paires_rcp_complets||0);
     const ddStatus = data.ddinter_statut;
     const ddSummary = ddStatus
       ? `<p class="text-xs mt-2"><b>DDInter :</b> ${ddStatus.disponible
           ? `${Number(data.nb_paires_signalees_ddinter)||0} paire(s) avec un signal dans la base locale.`
           : `Base indisponible (${esc(ddStatus.motif||'raison inconnue')}). Les résultats DDInter n’ont pas pu être évalués.`}</p>`
       : `<p class="text-xs mt-2">DDInter : connecteur non présent dans cette version du serveur.</p>`;
     // META_SAFE_ORDONNANCE_V2 — présentation de la couverture réelle
    return `<div class="border rounded-xl bg-slate-50 p-3 mb-3"><div class="font-semibold text-sm">${data.nb_paires} paires examinées · ${data.nb_alertes_documentees} interaction(s) classée(s) · ${data.nb_mentions_rcp||0} mention(s) RCP à interpréter</div><p class="text-xs mt-1 font-semibold">${data.nb_surveillance_rcp||0} association(s) avec surveillance RCP sans catégorie formelle établie.</p><p class="text-xs mt-1 font-semibold">${fully}/${data.nb_paires} paire(s) avec les deux rubriques 4.5 accessibles — données non exhaustives.</p><p class="text-xs text-slate-600 mt-1">${esc(data.message)}</p>${ddSummary}</div>
      ${data.alerte_cumulative ? `<div class="border-2 border-amber-400 bg-amber-50 rounded-xl p-3 mb-3 text-sm"><b>⚠ ${esc(data.alerte_cumulative.titre)}</b><p class="mt-1">${esc(data.alerte_cumulative.detail)}</p><p class="text-xs mt-1">${esc((data.alerte_cumulative.medicaments||[]).join(" + "))}</p></div>` : ""}
      <div class="space-y-3">${list}</div>
      ${cypExplorationPanel()}<!-- METASAFE_ORDONNANCE_V3 -->
      <div class="rounded-lg bg-sky-50 border border-sky-200 p-3 mt-3 text-sm text-sky-900"><b>Couverture des RCP :</b> ${good}/${cov.length} RCP récupéré(s), ${with45}/${cov.length} rubrique(s) 4.5 disponible(s). Une rubrique consultée ne prouve pas la complétude de ses interactions. Les autres paires ne sont PAS considérées sans risque.
       <details class="mt-2 text-xs"><summary class="cursor-pointer">Spécialités consultées et éventuelles erreurs</summary>
       ${cov.map(x=>`<p class="mt-2"><b>${esc(x.medicament)}</b> : ${esc(x.status)}${x.specialite?' — '+esc(x.specialite):''}. ${x.substances?.length?'Principes actifs : '+esc(x.substances.join(', '))+'. ':''}${x.classes_reconnues?.length?'Classes reconnues (indicatives) : '+esc(x.classes_reconnues.join(', '))+'. ':''}Rubrique 4.5 : ${x.rubrique45?'retrouvée':'non récupérée'}. ${esc(x.message||'')} ${x.url?`<a href="${link(x.url)}" target="_blank" rel="noopener" class="underline text-sky-800">RCP</a>`:''}</p>`).join('')}</details></div>`;
  }

  // METASAFE_CYP_V4 -- independent exploratory model panel; no clinical severity rewriting.
  function cypExplorationPanel(){
    return `<section class="rounded-xl border border-teal-200 bg-teal-50/60 p-4 mt-4" id="ordonnanceCypSection">
      <h3 class="font-semibold text-teal-900">🧬 Interactions métaboliques potentielles — prédictions IA</h3>
      <p class="text-sm text-slate-700 mt-1">Complément exploratoire aux interactions RCP classées ci-dessus. Compare les profils <b>substrat / inhibiteur CYP</b> des molécules reconnues. <b>Aucune hypothèse IA ne modifie la gravité RCP.</b></p>
      <label class="block text-sm mt-3 text-slate-700"><input id="ordonnanceCypDeep" type="checkbox" class="mr-2 align-middle">Ajouter Deep-PK s’il fournit des endpoints CYP explicites (peut être très long ; 4 médicaments maximum)</label>
      <button type="button" id="ordonnanceCypGo" class="mt-3 rounded-lg bg-teal-800 text-white font-semibold text-sm px-4 py-2 hover:bg-teal-900">Explorer les CYP avec les modèles IA</button>
      <p class="text-xs mt-2 text-amber-900">Les scores ADMET-AI sont des sorties de classifieurs, <b>pas des probabilités d’interaction clinique</b>. Induction CYP et effet des métabolites : non déduits automatiquement.</p>
      <div id="ordonnanceCypResult" class="mt-3" aria-live="polite"></div>
    </section>`;
  }

  function cypModelProof(p){
    const value=typeof p.valeur==='number' ? p.valeur.toLocaleString('fr-FR',{maximumFractionDigits:4}) : String(p.valeur??'—');
    return `<li><b>${esc(p.modele)}</b> · ${esc(p.endpoint)} : ${esc(value)} — ${p.positif?'signal selon ce modèle':'pas de signal selon ce modèle'}${p.interpretation ? ` <span class="text-slate-600">(${esc(p.interpretation)})</span>` : ''}</li>`;
  }

  function renderCypExploration(data){
    if(data.statut==='trop_de_medicaments_pour_deep_pk')return `<p class="rounded-lg border bg-amber-50 p-3 text-sm">${esc(data.message)}</p>`;
    const cover=(data.couverture||[]).map(x=>`<li class="py-2 border-b border-slate-200"><b>${esc(x.nom)}</b> : ${esc(x.etat)}${x.identite?` — structure : ${esc(x.identite)}`:''}
      <p class="text-xs text-slate-600">ADMET-AI : ${esc(x.admet||'indisponible')} (${Number(x.cyp_admet_disponibles)||0} sorties CYP) · Deep-PK : ${esc(x.deeppk||'non demandé')} (${Number(x.cyp_deeppk_disponibles)||0} sorties CYP)</p>${x.message?`<p class="text-xs text-amber-800">${esc(x.message)}</p>`:''}</li>`).join('');
    const alerts=(data.hypotheses||[]).map(x=>`<article class="rounded-lg border border-amber-200 bg-white p-3 mt-3">
      <div class="font-semibold text-sm">${esc(x.inhibiteur_potentiel)} → ${esc(x.substrat_potentiel)} · ${esc(x.enzyme)}</div>
      <p class="text-xs mt-1"><b>Hypothèse de mécanisme</b> : inhibiteur potentiel d’un CYP + substrat potentiel de ce même CYP.</p>
      ${x.divergence_modeles?'<p class="text-xs text-amber-900 font-semibold mt-1">⚠ Prédictions divergentes entre modèles</p>':''}
      <div class="grid sm:grid-cols-2 gap-3 mt-2 text-xs">
        <div><b>Inhibition potentielle :</b><ul class="list-disc pl-4 mt-1">${(x.inhibition||[]).map(cypModelProof).join('')}</ul></div>
        <div><b>Substrat potentiel :</b><ul class="list-disc pl-4 mt-1">${(x.substrat||[]).map(cypModelProof).join('')}</ul></div>
      </div>
      <p class="text-xs mt-2 text-slate-700">${esc(x.interpretation)}</p>
      <a class="text-xs underline text-sky-800 mt-1 inline-block" target="_blank" rel="noopener noreferrer" href="https://www.ema.europa.eu/en/scientific-guidelines/ich-m12-drug-interaction-studies">ICH M12 — interprétation des DDI</a>
    </article>`).join('');
    return `<div class="rounded-lg border bg-white p-3 text-sm"><b>${Number(data.nb_hypotheses)||0} hypothèse(s) CYP exploratoire(s)</b> · ${Number(data.nb_paires)||0} paire(s) d’ordonnance
        <p class="text-xs text-slate-700 mt-1">${esc(data.message||'') }</p></div>
      ${alerts||'<p class="rounded-lg border bg-white p-3 text-sm mt-2">Aucune hypothèse CYP calculable sur les endpoints et modèles disponibles. Cela ne prouve aucune absence d’interaction.</p>'}
      <details class="mt-3 border rounded-lg bg-white p-3 text-xs"><summary class="font-semibold cursor-pointer">Couverture réelle des modèles par médicament</summary><ul class="mt-2">${cover}</ul></details>`;
  }

  function init(){
    const form=target('#ordonnanceForm'); if(!form)return;
    draw();
    const cypRoot=target('#ordonnanceResultat');
    cypRoot?.addEventListener('click',async event=>{
      const trigger=event.target.closest('#ordonnanceCypGo');
      if(!trigger||!lastAnalysedMeds.length)return;
      const includeDeep=Boolean(target('#ordonnanceCypDeep')?.checked);
      const pane=target('#ordonnanceCypResult'); if(!pane)return;
      const token=++cypRequestId;
      trigger.disabled=true;
      pane.innerHTML='<p class="rounded-lg border bg-white p-3 text-sm">Analyse CYP en cours : identification des structures et inférences ADMET-AI… Deep-PK, si demandé, peut être lent.</p>';
      try{
        const res=await fetch('/api/ordonnance/explorer-cyp',{
          method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({medicaments:lastAnalysedMeds,inclure_deep_pk:includeDeep})
        });
        const data=await res.json();
        if(!res.ok)throw new Error(data.detail||'Analyse CYP indisponible');
        if(token!==cypRequestId)return;
        pane.innerHTML=renderCypExploration(data);
      }catch(error){if(token===cypRequestId)pane.textContent='Exploration CYP indisponible : '+error.message;}
      finally{if(token===cypRequestId)trigger.disabled=false;}
    });
    form.addEventListener('input',event=>{
      const id=event.target?.getAttribute('data-ord-name');
      if(id!=null&&rows[Number(id)]){rows[Number(id)].nom=event.target.value;lastAnalysedMeds=[];requestId++;cypRequestId++; const old=target('#ordonnanceResultat');if(old)old.textContent='Ordonnance modifiée : relancer son analyse avant l’exploration CYP.';}
    });
    form.addEventListener('change',event=>{
      const id=event.target?.getAttribute('data-ord-route');
      if(id!=null&&rows[Number(id)]){rows[Number(id)].voie=event.target.value;lastAnalysedMeds=[];requestId++;cypRequestId++;const old=target('#ordonnanceResultat');if(old)old.textContent='Voie modifiée : relancer l’analyse avant l’exploration CYP.';}
    });
    form.addEventListener('click',event=>{
      const button=event.target.closest('[data-ord-remove]');
      if(!button||rows.length<=2)return;
      rows.splice(Number(button.getAttribute('data-ord-remove')),1);
      lastAnalysedMeds=[]; requestId++;cypRequestId++;const old=target('#ordonnanceResultat');if(old)old.textContent='Ordonnance modifiée : relancer son analyse.';
      draw();
    });
    target('#ordonnanceAjouter')?.addEventListener('click',()=>{
      if(rows.length>=8)return;
      rows.push({nom:'',voie:'non_precisee'});lastAnalysedMeds=[];requestId++;cypRequestId++;const old=target('#ordonnanceResultat');if(old)old.textContent='Ordonnance modifiée : relancer son analyse.';draw();
    });
    form.addEventListener('submit',async event=>{
      event.preventDefault();
      const meds=rows.map(x=>({nom:x.nom.trim(),voie:x.voie})).filter(x=>x.nom);
      const output=target('#ordonnanceResultat'),button=target('#ordonnanceAnalyser');
      if(meds.length<2){output.textContent='Ajoute au moins deux médicaments pour analyser une ordonnance.';return;}
      const id=++requestId;cypRequestId++;lastAnalysedMeds=[];
      button.disabled=true;
      output.innerHTML='<div class="rounded-lg border bg-slate-50 p-4 text-sm">Analyse des associations documentées…</div>';
      try {
        const response=await fetch('/api/ordonnance/analyser',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({medicaments:meds})});
        const data=await response.json();
        if(!response.ok)throw new Error(data.detail||'Analyse indisponible');
        if(id!==requestId)return;
        lastAnalysedMeds=meds.map(m=>({...m})); cypRequestId++;
        output.innerHTML=renderPairs(data);
        button.disabled=false;
      } catch(error){if(id===requestId){output.textContent='Analyse impossible : '+error.message;button.disabled=false;}}
    });
  }

  window.SimulationOrdonnance={html,init};
})();
