/* Comparateur ADME : uniquement les prédictions effectivement retournées par Deep-PK.
 * Le rapport patient n'est affiché qu'à la fin de l'interrogation ou au délai limite.
 * Jamais de « fiabilité » chiffrée inventée.
 */
(function(root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  root.AdmeUnified = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function() {
  'use strict';
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const CATEGORIES=['absorption','distribution','metabolisme','elimination','toxicite'];
  // Même grande propriété ne signifie PAS même protocole/assay/threshold.
  // comparisons are only attempted for explicit binary endpoints with analogous definitions.
  const MATCHES = [
    {group:'absorption', id:'bioavail20', label:'Biodisponibilité orale (seuil 20 %)', ai:'Bioavailability_Ma', dp:/human oral bioavailability\s*20\s*%|absorption_f20\b/i, mode:'binary'},
    {group:'absorption', id:'hia', label:'Absorption intestinale humaine', ai:'HIA_Hou', dp:/human intestinal absorption|absorption_hia\b/i, mode:'binary'},
    {group:'absorption', id:'caco', label:'Perméabilité Caco-2', ai:'Caco2_Wang', dp:/caco\s*[- ]?\s*2|absorption_caco_2/i, mode:'numeric', unit:'log(Papp)'},
    {group:'absorption', id:'pgp', label:'Inhibition P-glycoprotéine (P-gp)', ai:'Pgp_Broccatelli', dp:/p[- ]?glycoprotein inhibitor|pgp_inhibitor/i, mode:'binary'},
    {group:'absorption', id:'solubility', label:'Solubilité aqueuse', ai:'Solubility_AqSolDB', dp:/aqueous solubility|water solubility|absorption_log_s/i, mode:'non-equivalent'},
    {group:'distribution', id:'bbb', label:'Passage barrière hémato-encéphalique', ai:'BBB_Martins', dp:/blood.?brain barrier|\bBBB\b|distribution_bbb/i, mode:'binary'},
    {group:'distribution', id:'ppb', label:'Liaison aux protéines plasmatiques', ai:'PPBR_AZ', dp:/plasma protein binding|distribution_ppb|protein bound/i, mode:'non-equivalent'},
    {group:'distribution', id:'vdss', label:'Volume de distribution (Vdss)', ai:'VDss_Lombardo', dp:/volume of distribution|distribution_vdss/i, mode:'non-equivalent'},
    {group:'metabolisme', id:'cyp1a2', label:'Inhibition CYP1A2', ai:'CYP1A2_Veith', dp:/cyp1a2.*inhibit|inhibit.*cyp1a2/i, mode:'binary'},
    {group:'metabolisme', id:'cyp2c19', label:'Inhibition CYP2C19', ai:'CYP2C19_Veith', dp:/cyp2c19.*inhibit|inhibit.*cyp2c19/i, mode:'binary'},
    {group:'metabolisme', id:'cyp2c9', label:'Inhibition CYP2C9', ai:'CYP2C9_Veith', dp:/cyp2c9.*inhibit|inhibit.*cyp2c9/i, mode:'binary'},
    {group:'metabolisme', id:'cyp2d6', label:'Inhibition CYP2D6', ai:'CYP2D6_Veith', dp:/cyp2d6.*inhibit|inhibit.*cyp2d6/i, mode:'binary'},
    {group:'metabolisme', id:'cyp3a4', label:'Inhibition CYP3A4', ai:'CYP3A4_Veith', dp:/cyp3a4.*inhibit|inhibit.*cyp3a4/i, mode:'binary'},
    {group:'metabolisme', id:'cyp2c9substrate', label:'Substrat CYP2C9', ai:'CYP2C9_Substrate_CarbonMangels', dp:/cyp2c9.*substrate|substrate.*cyp2c9/i, mode:'binary'},
    {group:'metabolisme', id:'cyp2d6substrate', label:'Substrat CYP2D6', ai:'CYP2D6_Substrate_CarbonMangels', dp:/cyp2d6.*substrate|substrate.*cyp2d6/i, mode:'binary'},
    {group:'metabolisme', id:'cyp3a4substrate', label:'Substrat CYP3A4', ai:'CYP3A4_Substrate_CarbonMangels', dp:/cyp3a4.*substrate|substrate.*cyp3a4/i, mode:'binary'},
    {group:'elimination', id:'half-life', label:'Demi-vie', ai:'Half_Life_Obach', dp:/half[- ]?life|half_life/i, mode:'non-equivalent'},
    {group:'elimination', id:'clearance', label:'Clairance hépatocytaire', ai:'Clearance_Hepatocyte_AZ', dp:/hepatocyte.*clearance|clearance.*hepatocyte/i, mode:'non-equivalent'},
    {group:'elimination', id:'microsome', label:'Clairance microsomale', ai:'Clearance_Microsome_AZ', dp:/microsom.*clearance|clearance.*microsom/i, mode:'non-equivalent'},
    {group:'toxicite', id:'ames', label:'Mutagénicité (AMES)', ai:'AMES', dp:/\bames\b|mutagenicity/i, mode:'binary'},
    {group:'toxicite', id:'herg', label:'Canal hERG', ai:'hERG', dp:/\bherg\b/i, mode:'binary'},
    {group:'toxicite', id:'dili', label:'Hépatotoxicité (DILI)', ai:'DILI', dp:/drug.induced liver injury|\bdili\b|hepatotoxicity/i, mode:'non-equivalent'},
    {group:'toxicite', id:'clintox', label:'Toxicité clinique (classifieur)', ai:'ClinTox', dp:/\bclinical toxicity\b|clintox/i, mode:'non-equivalent'},
    {group:'toxicite', id:'carcino', label:'Cancérogénicité', ai:'Carcinogens_Lagunin', dp:/carcinogenicity|carcinogens/i, mode:'non-equivalent'},
    {group:'toxicite', id:'ld50', label:'Toxicité aiguë (LD50)', ai:'LD50_Zhu', dp:/\bld50\b|lethal dose/i, mode:'non-equivalent'},
  ];
  const AI_EXTRAS={
    absorption:/Bioavail|HIA|Caco|PAMPA|Pgp|Solubility|Lipophilicity|Hydration|LogP/i,
    distribution:/BBB|PPBR|VDss|Blood.Brain|Plasma/i,
    metabolisme:/^CYP|^NR-|^SR-/i,
    elimination:/Half.Life|Clearance|Excret|Renal/i,
    toxicite:/AMES|DILI|hERG|LD50|ClinTox|Carcinog|Skin_Reaction|^NR-|^SR-/i
  };
  function parseDeep(raw) {
    const records={};
    for (const [key,value] of Object.entries(raw || {})) {
      let path=String(key).replace(/^\d+\./,'');
      let kind, endpoint;
      const bracket=path.match(/\[([^\]]+)\]\s+(Predictions|Probability|Interpretation)$/i);
      if(bracket){endpoint=bracket[1];kind=bracket[2].toLowerCase();}
      else {
        const legacy=path.match(/^(Predictions|Probability|Interpretation)_(.+)$/i);
        if(!legacy) continue;
        kind=legacy[1].toLowerCase();endpoint=legacy[2].replace(/_/g,' ');
      }
      if(!records[endpoint]) records[endpoint]={endpoint};
      records[endpoint][kind]=value;
    }
    return Object.values(records).filter(r=>Object.prototype.hasOwnProperty.call(r,'predictions'));
  }
  function deepGroup(name) {
    const n=name.toLowerCase();
    if(/^(absorption[\/\s_])/.test(n))return 'absorption';
    if(/^(distribution[\/\s_])/.test(n))return 'distribution';
    if(/^(metabolism|metabolisme)[\/\s_]/.test(n))return 'metabolisme';
    if(/^(excretion|elimination)[\/\s_]/.test(n))return 'elimination';
    if(/toxicity|toxicologie|tox21/.test(n))return 'toxicite';
    return null;
  }
  const number = v => typeof v==='number' && Number.isFinite(v);
  function probability(v) {if (number(v)&&v>=0&&v<=1) return Math.round(v*1000)/10;return null;}
  function classOfDeep(value) {
    if(typeof value!=='string')return null;
    const x=value.toLowerCase().trim();
    if(/^(non[ -]|not |inactive|negative|poor|low |impermeable|nonpermeable|nonabsorbed)/.test(x))return false;
    if(/^(active|positive|absorbed|bioavailable|inhibitor|substrate|permeable|penetrant|high )/.test(x))return true;
    return null;
  }
  function aiClass(value) {return number(value)&&value>=0&&value<=1 ? value>=.5 : null;}
  function display(v) {
    if(number(v))return Number(v.toPrecision(5)).toLocaleString('fr-FR',{maximumFractionDigits:5});
    return String(v??'—');
  }
  function groupRows(group, aiRaw, deepRaw) {
    const ai=aiRaw||{}, dp=parseDeep(deepRaw);
    const usedAI=new Set(), usedDp=new Set(), rows=[];
    for(const m of MATCHES.filter(x=>x.group===group)) {
      const aiVal=ai[m.ai], hasAI=aiVal!==undefined&&aiVal!==null;
      const idx=dp.findIndex((r,i)=>!usedDp.has(i)&&m.dp.test(r.endpoint));
      const dr=idx>=0?dp[idx]:null;
      if(!dr)continue; // Aucun tableau comparatif sans prédiction Deep-PK pour ce paramètre.
      if(hasAI)usedAI.add(m.ai);
      if(idx>=0)usedDp.add(idx);
      let agreement='single';
      if(hasAI&&dr) {
        agreement='not_comparable';
        const a=aiClass(aiVal),b=classOfDeep(dr.predictions);
        // Une concordance de classification ne vaut pas preuve d'accord scientifique.
        if(m.mode==='binary'&&a!==null&&b!==null) agreement=a===b?'same_class':'different_class';
        // Comparer seulement des chiffres dotés de la même unité documentée.
        // Ne JAMAIS calculer un "pourcentage de fiabilité" par différence de valeurs.
        if(m.mode==='numeric'&&number(aiVal)&&number(dr.predictions)) {
          agreement=Math.abs(aiVal-dr.predictions)<0.0005?'same_value':'different_value';
        }
      }
      rows.push({id:m.id,label:m.label,ai:hasAI?aiVal:null,aiKey:hasAI?m.ai:null,
                 deep:dr,agreement,comparable:m.mode==='binary',unit:m.unit||null});
    }
    // Les sorties ADMET-AI seules restent dans les autres rubriques de MetaSafe,
    // pas dans le tableau comparatif qui exige une vraie valeur Deep-PK.
    for(let i=0;i<dp.length;i++) {
      if(!usedDp.has(i)&&deepGroup(dp[i].endpoint)===group)
        rows.push({id:'dp:'+i,label:dp[i].endpoint.split('/').pop(),ai:null,aiKey:null,
                   deep:dp[i],agreement:'single',extra:true});
    }
    return rows;
  }
  const STATUSES={same_class:['Concordance indicative','text-teal-800 bg-teal-50'],different_class:['Prédictions divergentes','text-amber-900 bg-amber-50'],same_value:['Valeurs identiques · même unité','text-teal-800 bg-teal-50'],different_value:['Valeurs numériques différentes','text-amber-900 bg-amber-50'],not_comparable:['Méthodes ou unités à vérifier','text-slate-700 bg-slate-100']};
  function render(group, ai, deep, status) {
    const rows=groupRows(group,ai,deep);
    const head=`<div class="flex flex-wrap items-center justify-between gap-3 mb-3"><div><h3 class="font-semibold text-base">Résultats ADME consolidés</h3><p class="text-xs text-slate-600">Un paramètre, plusieurs sources · valeurs comparées seulement lorsque leur sens le permet</p></div><div class="text-xs text-slate-600">ADMET-AI : ${Object.keys(ai||{}).filter(k=>!k.includes('percentile')).length?'chargé':'indisponible'} · Deep-PK : ${esc(status||'en attente')}</div></div>`;
    const note='<p class="text-xs text-amber-900 mt-3">⚠ Un score de classification (ex. 82 %) n’est <b>pas un pourcentage de fiabilité</b>, ni une fréquence clinique. La fiabilité validée pour cette molécule n’est pas disponible ; les modèles peuvent différer par seuil, jeu d’entraînement, unité ou type de tâche.</p>';
    const body=rows.map(r=>{
      const dp=r.deep;
      const isProbAI=r.comparable&&probability(r.ai)!==null;
      const a=r.ai===null?'<span class="text-slate-400">Non prédit</span>':`<strong>${esc(display(r.ai))}</strong>${isProbAI?`<p class="text-[11px] text-slate-600">P(classe positive) : ${esc(display(probability(r.ai)))} % · fiabilité : N/D</p>`:'<p class="text-[11px] text-slate-500">Fiabilité : N/D</p>'}`;
      const p=dp?probability(dp.probability):null;
      const d=dp?`<strong>${esc(display(dp.predictions))}</strong>${p!==null?`<p class="text-[11px] text-slate-600">Score fourni : ${esc(display(p))} % · fiabilité : N/D</p>`:'<p class="text-[11px] text-slate-500">Fiabilité : N/D</p>'}${dp.interpretation?`<p class="text-[11px] text-slate-500 mt-1">${esc(dp.interpretation)}</p>`:''}`:'<span class="text-slate-400">Non prédit</span>';
      const s=STATUSES[r.agreement];
      const flag=s?`<span class="text-[11px] px-2 py-1 rounded ${s[1]}">${s[0]}</span>`:'';
      return `<tr class="border-t align-top"><th class="p-3 text-left text-sm font-medium min-w-[180px]">${esc(r.label)}${r.unit?`<p class="text-[11px] font-normal text-slate-500">Unité déclarée : ${esc(r.unit)}</p>`:''}<div class="mt-2">${flag}</div></th><td class="p-3 text-sm min-w-[190px]">${a}</td><td class="p-3 text-sm min-w-[190px]">${d}</td></tr>`;
    }).join('');
    const table=rows.length?`<div class="overflow-x-auto"><table class="w-full text-sm border-collapse"><thead><tr class="bg-slate-100 text-left"><th class="p-3">Paramètre</th><th class="p-3">ADMET-AI</th><th class="p-3">Deep-PK</th></tr></thead><tbody>${body}</tbody></table></div>`:'<p class="text-sm text-slate-500">Aucun paramètre disponible dans cette catégorie.</p>';
    return `${head}${table}${note}`;
  }
   // CYPstrate est un classifieur de substrat CYP, distinct des sorties d'inhibition.
   // Ne jamais interpréter "neighbor" comme une probabilité biologique.
   function renderCypstrate(payload) {
     const entry=Array.isArray(payload?.resultats)?payload.resultats[0]:null;
     if(!entry || !Array.isArray(entry.predictions)){
       return '<p class="text-sm text-amber-900">Aucune prédiction CYPstrate disponible. Cela ne prouve pas l’absence de métabolisme.</p>';
     }
     const labels={'Substrate':'Substrat prédit','Non-substrate':'Non-substrat prédit','No prediction':'Pas de prédiction'};
     const classes={'Substrate':'text-teal-900 bg-teal-50','Non-substrate':'text-slate-700 bg-slate-100','No prediction':'text-amber-900 bg-amber-50'};
     const body=entry.predictions.map(v=>{
       const raw=String(v.prediction_brute||'');
       const label=labels[raw]||'Résultat non reconnu';
       const tone=classes[raw]||'text-amber-900 bg-amber-50';
       return `<tr class="border-t border-slate-200"><th class="p-3 text-left font-medium">${esc(v.enzyme)}</th><td class="p-3"><span class="inline-block rounded-md px-2 py-1 text-xs font-semibold ${tone}">${esc(label)}</span></td></tr>`;
     }).join('');
     const neighbors=entry.predictions.filter(v=>v.neighbor!==null&&v.neighbor!==undefined)
       .map(v=>`<li><b>${esc(v.enzyme)}</b> : ${esc(v.neighbor)}</li>`).join('');
     return `<div class="rounded-xl border border-teal-200 bg-white overflow-hidden">
       <div class="p-3 bg-teal-50 text-sm"><b>Prédictions CYPstrate récupérées</b> · ${entry.predictions.length} isoenzymes
        <p class="text-xs text-slate-600 mt-1">État du job : ${esc(payload.statut_serveur||'inconnu')} (une sérialisation en cours n’empêche pas toujours la récupération)</p></div>
       <div class="overflow-x-auto"><table class="w-full min-w-[330px] text-sm"><thead><tr class="bg-slate-100"><th class="p-3 text-left">Enzyme</th><th class="p-3 text-left">Statut du substrat</th></tr></thead><tbody>${body}</tbody></table></div>
       ${entry.problems?.length?`<p class="text-xs p-3 text-amber-900">Avertissements du modèle : ${esc(entry.problems.join(' ; '))}</p>`:''}
       <p class="text-xs text-amber-900 px-3 pt-3">Prédictions in silico de statut substrat, pas des voies métaboliques confirmées ni une mesure de leur contribution in vivo. Ni inhibition ni induction ni gravité clinique déduite.</p>
       ${neighbors?`<details class="m-3 border rounded-lg p-3"><summary class="text-xs font-semibold cursor-pointer">Indicateurs techniques « neighbor »</summary><p class="text-xs text-slate-600 my-2">Valeurs brutes renvoyées par le serveur ; ce ne sont pas des pourcentages de fiabilité ou des probabilités de métabolisation.</p><ul class="grid grid-cols-2 sm:grid-cols-3 gap-1 text-xs">${neighbors}</ul></details>`:''}
       <p class="text-xs text-slate-500 px-3 pb-3">SMILES traité : <span class="font-mono break-all">${esc(entry.smiles_standardise||entry.smiles||'non fourni')}</span></p>
     </div>`;
   }
  return {MATCHES,CATEGORIES,parseDeep,groupRows,render,probability,classOfDeep,renderCypstrate};
});
