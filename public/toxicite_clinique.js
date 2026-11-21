/* MetaSafe × VIDAL — unified clinical and predicted toxicity presentation.
   Documentary alerts are not ADMET predictions. Nothing here imputes risk
   from missing data or treats predicted class scores as clinical incidence. */
(function(){'use strict';
  const trim = s => String(s == null ? '' : s).trim();
  function topic(record){
    const text=(trim(record.titre)+' '+trim(record.id)).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
    if(/suicid/.test(text))return 'suicidalite';
    if(/rhabdomyol/.test(text))return 'rhabdomyolyse';
    if(/myopath.*necros|necros.*myopath/.test(text))return 'myopathie-necrosante';
    if(/stevens.johnson/.test(text))return 'stevens-johnson';
    if(/anaphylax/.test(text))return 'anaphylaxie';
    if(/agranulocyt/.test(text))return 'agranulocytose';
    return 'notice:'+trim(record.id||record.titre).toLowerCase();
  }
  function domain(record){
    const text=(trim(record.titre)+' '+trim(record.id)).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
    if(/suicid|depress|psychiatr|humeur|neurotox/.test(text))return 'Neuropsychiatrique';
    if(/myopath|rhabdomyol|muscul/.test(text))return 'Musculaire';
    if(/hepat|foie|dili/.test(text))return 'Hépatique';
    if(/nephro|renal|rein/.test(text))return 'Rénale';
    if(/cardio|torsade|rythme/.test(text))return 'Cardiovasculaire';
    if(/respir/.test(text))return 'Respiratoire';
    if(/cutan|stevens|lyell|necrol.*epiderm/.test(text))return 'Cutanée';
    if(/immun|anaphylax/.test(text))return 'Immunologique';
    return 'Vigilance clinique';
  }
  const priority={contre_indications:0,effet_indesirable_grave_documente:1,effet_grave_documente:1,interaction_a_risque:2};
  function normalizedEntries(data){
    const official=Array.isArray(data.official_alerts)?data.official_alerts:[];
    const findings=Array.isArray(data.findings)?data.findings:[];
    const rows=[];
    for(const a of official)rows.push({...a,_isOfficial:true});
    for(const a of findings)rows.push({...a,_isOfficial:false});
    const groups=new Map();
    for(const a of rows){
      const key=topic(a);
      if(!groups.has(key))groups.set(key,[]);
      groups.get(key).push(a);
    }
    return [...groups.values()].sort((left,right)=>{
      const rank=a=>a._isOfficial?1:(priority[a.categorie]??3);
      return Math.min(...left.map(rank))-Math.min(...right.map(rank));
    });
  }
  function render(data, fallback, esc){
    const entries=normalizedEntries(data);
    const status=data.status||'unavailable';
    const hasDoc=['ok','partial'].includes(status);
    const originText=data.origin==='rcp'?'RCP français sélectionné':data.origin==='fda'?'Notice FDA (États-Unis)':'RCP / FDA non récupérés';
    const context=`<div class="text-xs bg-slate-100 rounded-lg p-3 mb-3 text-slate-700"><b>Couverture documentaire :</b> ${esc(originText)}${data.nom_specialite?' · '+esc(data.nom_specialite):''}${data.cis?' · CIS '+esc(data.cis):''}. ${status==='unavailable'?'Le risque clinique ne peut pas être évalué de manière exhaustive.':''}</div>`;
    const cards=entries.map(group=>{
      const main=group.find(x=>x._isOfficial)||group[0];
      const type=main.categorie==='contre_indications'?'Contre-indication (RCP 4.3)'
       :main.categorie==='interaction_a_risque'?'Interaction à risque'
       :main.categorie==='mention_documentaire_a_verifier'?'Mention textuelle du RCP · à vérifier' :main._isOfficial?'Avis réglementaire vérifié':'Toxicité grave mentionnée dans le RCP / la notice';
      const links=group.flatMap(x=>x._isOfficial?(x.sources||[]):x.url?[{nom:x.source||'RCP / FDA',url:x.url}]:[])
         .filter(x=>/^https:\/\//.test(x.url||''));
      const seen=new Set();
      const sources=links.filter(x=>{if(seen.has(x.url))return false;seen.add(x.url);return true;})
       .map(x=>`<a class="text-xs underline text-sky-800 mr-3" href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.nom||'Source officielle')}</a>`).join('');
      const details=group.map(x=>{
        const s=x._isOfficial?x.detail:(x.extrait||x.resume);
        return `<p class="text-sm mt-2">${esc(s||'')}</p>${x._isOfficial&&x.conduite?`<p class="text-sm font-semibold mt-2">Recommandation figurant dans l’avis : ${esc(x.conduite)}</p>`:''}${x._isOfficial&&x.perimetre?`<p class="text-xs mt-2">Périmètre : ${esc(x.perimetre)}</p>`:''}${x.rubrique?`<p class="text-xs mt-2">Rubrique RCP : ${esc(x.rubrique)}</p>`:''}`;
      }).join('');
      const uncertain=group.every(x=>x.categorie==='mention_documentaire_a_verifier');
      return `<article class="rounded-xl border ${uncertain?'border-amber-200 bg-amber-50':'border-red-200 bg-red-50'} p-4"><div class="flex flex-wrap items-center gap-2 mb-2"><span class="text-xs bg-white border rounded-full px-2 py-1">${esc(domain(main))}</span><span class="text-xs font-semibold text-red-900">${esc(type)}</span></div><h4 class="font-semibold text-slate-900">${esc(main.titre||'Signal documentaire')}</h4>${details}<div class="mt-3">${sources}</div></article>`;
    });
    const fda=(status==='unavailable'&&Array.isArray(fallback))?fallback:[];
    const fallbackHtml=fda.map(a=>`<article class="rounded-lg border p-3"><b>${esc(a.titre)}</b><p class="text-sm mt-1">${esc(a.detail)}</p><p class="text-xs">Notice FDA reçue dans le rapport ; vérifier l’identité de la spécialité.</p></article>`).join('');
    const warning=entries.length?'':`<p class="bg-amber-50 border border-amber-200 rounded-lg p-3 text-sm">Aucune toxicité grave détectée par les sources disponibles. Cela ne signifie ni absence de risque ni absence de toxicité grave documentée ailleurs.</p>`;
    const limitations=status!=='ok'?`<p class="text-sm text-amber-900 mt-3">⚠ Couverture incomplète : ${esc(data.message||data.rcp_error||'RCP français indisponible ou accès partiel.')}</p>`:'';
    const fullLink=/^https:\/\//.test(data.url||'')?`<a href="${esc(data.url)}" target="_blank" rel="noopener noreferrer" class="underline text-sky-800 text-xs">Voir le document réglementaire complet</a>`:'';
    return {count:entries.length, html:context+`<div class="grid md:grid-cols-2 gap-3">${cards.join('')}${fallbackHtml}</div>`+warning+limitations+`<p class="text-xs text-slate-500 mt-3">Registre d’avis ciblé non exhaustif et extraction automatique limitée. Les données réglementaires sont distinctes des prédictions in silico. ${fullLink}</p>`};
  }
  function label(count,unavailable){return count?`Toxicité ⚠ ${count}`:unavailable?'Toxicité · ?':'Toxicité';}
  window.MetaSafeToxicite=Object.freeze({topic,domain,normalizedEntries,render,label});
})();
