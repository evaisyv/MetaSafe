/* MetaSafe : 4 métabolites prioritaires maximum, sans étiqueter les prédictions "majeures". */
(function(){
 'use strict';
 let serial=0, currentReport=null, selected=[], activeRequests=0;
 const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const structure=smiles=>`<img class="w-full h-32 object-contain bg-white rounded border" loading="lazy" alt="Structure chimique" src="/api/structure?smiles=${encodeURIComponent(smiles)}">`;
 const baseText='<p class="text-xs text-slate-500">Sélection limitée à 4 : métabolites importants documentés en priorité, puis candidats à examiner. Les prédictions des moteurs ne renseignent pas l’abondance in vivo.</p>';
 function host(){return document.getElementById('metasafePrincipauxMetabolites');}
 function mount(report){
   currentReport=report; ++serial; selected=[];
   if(host())host().remove();
   const anchor=document.getElementById('fusionMergedResult');
   if(!anchor)return;
   const panel=document.createElement('section');panel.id='metasafePrincipauxMetabolites';panel.className='border border-slate-200 rounded-xl bg-white p-4 mb-4 space-y-3';
   panel.innerHTML=`<div><h3 class="font-bold">Métabolites prioritaires — preuves et signaux (4 max.)</h3>${baseText}</div><div id="metasafePrincipauxContenu" aria-live="polite" class="text-sm">Recherche des métabolites cliniquement documentés…</div>`;
   anchor.parentNode.insertBefore(panel,anchor);
   void refresh(report,[]);
 }

 const toxicDefinitions={
  AMES:['Mutagénicité (test Ames)','Signal prédit de mutagénicité dans le test bactérien.'],
  Carcinogens_Lagunin:['Cancérogénicité','Signal prédit à partir de données expérimentales, sans preuve de risque humain.'],
  ClinTox:['Toxicité clinique (modèle ClinTox)','Signal du jeu de données ClinTox; pas une fréquence d’effets indésirables chez les patients.'],
  DILI:['Atteinte hépatique médicamenteuse','Signal prédit de toxicité hépatique.'],
  hERG:['Blocage du canal cardiaque hERG','Signal prédit d’inhibition hERG; ne mesure pas le QT réel.']
 };
 function modelScoreLabel(e){
  const value=esc(e.score);
  if(String(e.source||'').toLowerCase()==='sygma'){
   return 'indice de classement SyGMa '+value+' (ni quantité formée, ni toxicité)';
  }
  return 'score interne du moteur '+value+' (non comparable aux autres modèles)';
 }
 function interpretToxicity(data){
  const raw=data&&data.endpoints_bruts;
  if(!raw||typeof raw!=='object'||!Object.keys(raw).length){
   return '<div class="border border-slate-200 rounded p-3">ADMET-AI : aucune prédiction toxicologique récupérée. Risque inconnu.</div>';
  }
  const results=[],unknown=[],rows=[];
  for(const [key,value] of Object.entries(raw)){
   const definition=toxicDefinitions[key];
   const n=Number(value);
   const valid=definition&&typeof value==='number'&&Number.isFinite(n)&&n>=0&&n<=1;
   if(!valid){
    unknown.push(key);
    rows.push('<tr class="border-t"><th class="text-left p-2">'+esc(key)+'</th><td class="p-2">'+esc(value)+'</td><td class="p-2 text-slate-600">Non interprétable : définition ou valeur non vérifiée.</td></tr>');
    continue;
   }
   results.push({name:key,value:n});
   const positive=n>=0.5;
   const borderline=n>=0.4&&n<0.6;
   const state=positive?'Signal positif du classifieur au seuil indicatif de 0,50':
     borderline?'Proche du seuil indicatif : incertitude':
     'Pas de signal positif au seuil indicatif de 0,50';
   const tone=positive?'text-amber-900 bg-amber-50':
     borderline?'text-amber-800 bg-amber-50':'text-slate-700 bg-slate-50';
   rows.push('<tr class="border-t"><th class="text-left p-2 align-top">'+esc(definition[0])+
     '<div class="text-xs font-normal text-slate-500">'+esc(definition[1])+'</div></th>'+
     '<td class="p-2 align-top font-semibold tabular-nums">'+n.toFixed(4)+'</td>'+
     '<td class="p-2 align-top"><span class="inline-block rounded px-2 py-1 text-xs '+tone+'">'+state+'</span></td></tr>');
  }
  const positiveCount=results.filter(r=>r.value>=0.5).length;
  const closeCount=results.filter(r=>r.value>=0.4&&r.value<0.5).length;
  const headline=results.length===0?'Aucune sortie qualifiable':
    positiveCount?'Signaux toxicologiques PRÉDITS à vérifier : '+positiveCount:
    closeCount?'Aucun signal positif à 0,50, mais '+closeCount+' résultat(s) proches du seuil':
    'Aucun signal positif à 0,50 parmi les paramètres interprétables';
  return '<div class="border border-slate-200 rounded p-3 space-y-3 bg-white">'+
   '<div class="font-semibold text-sm">'+headline+'</div>'+
   '<p class="text-xs text-slate-700">Lecture de criblage ADMET-AI : un score entre 0 et 1 indique la sortie du classifieur pour la classe adverse. Le seuil 0,50 est une convention de présentation, non un seuil de sécurité validé. Il ne mesure pas la probabilité clinique d’un effet.</p>'+
   '<div class="overflow-x-auto"><table class="w-full text-xs border-collapse"><thead><tr class="bg-slate-100 text-left"><th class="p-2">Paramètre</th><th class="p-2">Valeur du modèle</th><th class="p-2">Lecture</th></tr></thead><tbody>'+
   rows.join('')+'</tbody></table></div>'+
   '<p class="text-xs font-medium text-amber-900">Toxicité réellement démontrée chez l’humain : non déterminée par ces prédictions. La dose, l’exposition humaine, les métabolites formés et les sources cliniques doivent être examinés séparément.</p>'+
   (unknown.length?'<p class="text-xs text-slate-500">Sorties non interprétées : '+esc(unknown.join(', '))+'.</p>':'')+
   '</div>';
 }

 function card(x,i){
   const doc=x.statut_documentaire?`<p class="text-xs text-teal-900 mt-2"><strong>${esc(x.statut_documentaire)}</strong> — ${esc(x.importance)}</p>`:
     '<p class="text-xs text-amber-900 mt-2">Candidat prédit : formation et exposition humaines non démontrées.</p>';
   const sources=(x.sources_modeles||[]).map(s=>`<span class="text-xs bg-slate-100 px-2 py-1 rounded">${esc(s)}</span>`).join(' ');
   const citations=(x.sources_documentaires||[]).map(s=>`<a href="${esc(s.url)}" rel="noopener noreferrer" target="_blank" class="underline text-teal-800">${esc(s.nom)}</a>`).join(' · ');
   return `<article class="border rounded-xl p-3 space-y-2 bg-white min-w-0" data-met-index="${i}">
     <p class="font-bold text-sm">${i+1}. ${esc(x.nom)}</p>${structure(x.smiles)}
     ${doc}<div class="flex gap-1 flex-wrap">${sources}</div>
     ${(x.alertes_structurales||[]).length?`<p class="text-xs text-amber-900">Motifs structuraux : ${esc(x.alertes_structurales.join(', '))}. Non confirmés comme toxicité.</p>`:''}
     ${citations?`<p class="text-xs">Sources : ${citations}</p>`:''}
     <p class="text-xs text-slate-600">Métabolite documenté ≠ toxicité démontrée. Les signaux structuraux et les prédictions doivent être vérifiés cliniquement.</p><details class="text-xs"><summary>Structure SMILES et indices des moteurs (détails techniques)</summary><p class="font-mono break-all mt-2">${esc(x.smiles)}</p>${(x.details_modeles||[]).map(e=>`<p class="mt-2">${esc(e.source)} : ${esc(e.reaction)} ${e.score!=null?' · '+modelScoreLabel(e):''}</p>`).join('')}</details>
     <button type="button" data-metasafe-tox="${i}" class="bg-teal-700 text-white rounded-lg px-3 py-2 text-xs font-semibold">Interpréter les signaux ADMET-AI de ce métabolite</button>
     <div data-metasafe-tox-result="${i}" class="text-xs text-slate-600"></div>
   </article>`;
 }
 async function refresh(report,candidates){
   currentReport=report;const current=++serial;
   const dest=document.getElementById('metasafePrincipauxContenu');if(!dest)return;
   dest.textContent='Sélection des métabolites prioritaires…';
   try{
     const res=await fetch('/api/metabolites-principaux/prioriser',{method:'POST',headers:{'Content-Type':'application/json'},
       body:JSON.stringify({parent_smiles:report?.identite?.smiles||'',parent_name:report?.nom||'',candidats:candidates||[]})});
     const data=await res.json();
     if(current!==serial||!document.getElementById('metasafePrincipauxContenu'))return;
     if(!res.ok)throw Error(data.detail||'Sélection indisponible');
     selected=data.principaux||[];
     // Garder tous les candidats consultables sans doublons visibles :
     // la galerie exhaustive se replie derrière un bouton de détails.
     const merged=document.getElementById('fusionMergedResult');
     const rawGrid=merged&&Array.from(merged.children).find(el=>el.classList.contains('grid'));
     if(rawGrid){
       const details=document.createElement('details');
       details.className='rounded-xl border border-slate-200 p-3 mt-3';
       details.dataset.metasafeAllMetabolites='1';
       const summary=document.createElement('summary');
       summary.className='cursor-pointer text-sm font-semibold';
       summary.textContent='Afficher tous les autres candidats prédits (détails)';
       merged.replaceChild(details,rawGrid);
       details.appendChild(summary);details.appendChild(rawGrid);
       rawGrid.classList.add('mt-3');
     }
     dest.innerHTML=selected.length?`<p class="text-xs text-slate-600 mb-3">${selected.length} fiche(s) retenue(s) parmi ${data.total_candidats_uniques} structure(s) connues ou prédites. ${esc(data.note)}</p><div class="grid sm:grid-cols-2 gap-3">${selected.map(card).join('')}</div>`:
       '<p class="text-sm text-slate-500">Aucun métabolite documenté dans notre référentiel restreint ; lancer GLORYx ou SyGMa pour sélectionner des candidats. Cette absence ne prouve pas l’absence de métabolisme.</p>';
   }catch(e){if(current===serial){const x=document.getElementById('metasafePrincipauxContenu');if(x)x.textContent='Sélection indisponible : '+String(e.message||e).slice(0,160);}}
 }
 async function predictOne(idx,button){
   if(!selected[idx]||activeRequests>=1)return;
   const mol=selected[idx];const current=serial;
   activeRequests++;button.disabled=true;
   const result=host()?.querySelector(`[data-metasafe-tox-result="${idx}"]`);
   if(result)result.textContent='Calcul ADMET-AI local en cours pour ce métabolite…';
   const controller=new AbortController(), timeout=setTimeout(()=>controller.abort(),120000);
   try{
     const res=await fetch('/api/metabolites-principaux/toxicite',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({metabolite_smiles:mol.smiles}),signal:controller.signal});
     const data=await res.json();if(!res.ok)throw Error(data.detail||'Toxicité indisponible');
     if(current!==serial||!host())return;
     const target=host().querySelector(`[data-metasafe-tox-result="${idx}"]`);if(!target)return;
     const ep=Object.entries(data.endpoints_bruts||{});
     target.innerHTML=interpretToxicity(data);
   }catch(error){if(current===serial&&host()){const t=host().querySelector(`[data-metasafe-tox-result="${idx}"]`);if(t)t.textContent='Calcul indisponible : '+(error.name==='AbortError'?'délai dépassé':String(error.message||error).slice(0,150));}}
   finally{clearTimeout(timeout);activeRequests--;if(button.isConnected)button.disabled=false;}
 }
 document.addEventListener('click',event=>{
   const button=event.target.closest?.('[data-metasafe-tox]');
   if(!button||!host()?.contains(button))return;
   const idx=Number(button.dataset.metasafeTox);if(Number.isInteger(idx))void predictOne(idx,button);
 });
 window.MetaSafeMetabolitesPrincipaux={mount,refresh};
})();

/* MetaSafe interpretation toxicologique des metabolites v1 */
