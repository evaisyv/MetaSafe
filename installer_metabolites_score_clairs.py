#!/usr/bin/env python3
"""Améliore la lecture des métabolites et les diagnostics du score clinique.

Ne modifie ni les calculs ADMET-AI, ni le barème, ni les routes serveur.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
METAB_MARK = "/* MetaSafe interpretation toxicologique des metabolites v1 */"
SCORE_MARK = "/* MetaSafe diagnostic couverture score v1 */"

TOX_HELPERS = r'''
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
'''

SCORE_HELPERS = r'''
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
  ['Couverture totale',coverage,70],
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
  '<strong>Pourquoi le score global /100 ne s’affiche pas</strong>'+
  criticalText+scenarioText+
  '<ul class="list-disc pl-5 space-y-1">'+list+
  '<li>Effet indésirable clinique qualifié : <strong>'+(eventReady?'oui':'non')+'</strong> — obligatoire.</li></ul>'+
  (explanations?'<details class="text-xs"><summary class="cursor-pointer font-medium">Voir les critères manquants</summary><ul class="list-disc pl-5 mt-2 space-y-1">'+explanations+'</ul></details>':'')+
  '<p class="text-xs">Un score global n’est pas forcé lorsque les preuves ne satisfont pas les règles du barème. Cela ne signifie pas que le médicament est sûr ou dangereux.</p>'+
  '</div>';
}
'''


class VersionIncompatible(RuntimeError):
    pass


def _replace_once(s: str, old: str, new: str, label: str) -> str:
    if s.count(old) != 1:
        raise VersionIncompatible(f"{label} : interface différente de la version attendue.")
    return s.replace(old, new, 1)


def patch_metabolites(s: str) -> str:
    if METAB_MARK in s:
        return s
    s = _replace_once(s, ' function card(x,i){',
                      TOX_HELPERS + '\n function card(x,i){',
                      'Fonctions de lecture des endpoints')
    start = '     target.innerHTML=ep.length?'
    finish = ';\n   }catch(error)'
    if s.count(start) != 1:
        raise VersionIncompatible('Affichage brut ADMET-AI introuvable.')
    begin = s.index(start)
    end = s.find(finish, begin)
    if end == -1:
        raise VersionIncompatible('Fin du rendu ADMET-AI introuvable.')
    s = s[:begin] + '     target.innerHTML=interpretToxicity(data);' + s[end+1:]
    s = _replace_once(s,
        "e.score!=null?' · score du moteur '+esc(e.score):''",
        "e.score!=null?' · '+modelScoreLabel(e):''",
        'Score SyGMa')
    s = _replace_once(s,
        'Calculer toxicité ADMET-AI de CE métabolite',
        'Interpréter les signaux ADMET-AI de ce métabolite',
        'Libellé du bouton')
    s = _replace_once(s,
        '🧬 Métabolites principaux à surveiller (4 max.)',
        'Métabolites prioritaires — preuves et signaux (4 max.)',
        'Titre des métabolites')
    s = _replace_once(s,
        '<details class="text-xs"><summary>SMILES et détails des modèles</summary>',
        '<p class="text-xs text-slate-600">Métabolite documenté ≠ toxicité démontrée. Les signaux structuraux et les prédictions doivent être vérifiés cliniquement.</p>'
        '<details class="text-xs"><summary>Structure SMILES et indices des moteurs (détails techniques)</summary>',
        'Avertissement documentaire')
    return s + '\n' + METAB_MARK + '\n'


def patch_score(s: str) -> str:
    if SCORE_MARK in s:
        return s
    s = _replace_once(s,'function scoreBox(score){',
                      SCORE_HELPERS + '\nfunction scoreBox(score){',
                      'Diagnostic du barème')
    insert = '  <div class="grid sm:grid-cols-2 lg:grid-cols-3 gap-2">'
    # La variable items est déjà incluse dans le template original.
    s = _replace_once(s,insert,
                      '  ' + '$' + '{scoreBlockers(score)}\n' + insert,
                      'Position des blocages de score')
    return s + '\n' + SCORE_MARK + '\n'


def install(root: Path) -> str:
    paths = {
        root / 'public' / 'metabolites_principaux_ui.js': patch_metabolites,
        root / 'public' / 'score_clinique_ui.js': patch_score,
    }
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        raise FileNotFoundError('Fichiers absents : ' + ', '.join(missing))
    original = {p:p.read_text(encoding='utf-8') for p in paths}
    updated = {p:transform(original[p]) for p, transform in paths.items()}
    if updated == original:
        return 'Correctif déjà installé.'
    if shutil.which('node'):
        with tempfile.TemporaryDirectory() as tmp:
            for p,text in updated.items():
                checkfile=Path(tmp) / p.name
                checkfile.write_text(text,encoding='utf-8')
                r=subprocess.run(['node','--check',str(checkfile)],
                                 capture_output=True,text=True,check=False)
                if r.returncode:
                    raise VersionIncompatible(p.name + ' : JavaScript invalide : ' + r.stderr[:300])
    stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    backup=root/('sauvegarde_avant_interpretation_metabolites_score_'+stamp)
    (backup/'public').mkdir(parents=True)
    for p in paths:
        shutil.copy2(p,backup/'public'/p.name)
    changed=[]
    try:
        for p,content in updated.items():
            if content != original[p]:
                # Sauvegarde créée avant écriture, restauration en cas d'échec.
                p.write_text(content,encoding='utf-8')
                changed.append(p)
    except OSError:
        for p in changed:
            shutil.copy2(backup/'public'/p.name,p)
        raise
    return ('Interpretation installee. Sauvegarde : '+backup.name+
            '\nActualiser MetaSafe avec Cmd + Maj + R.')


def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    args=parser.parse_args()
    try:
        print(install(args.root.resolve()))
    except (VersionIncompatible,FileNotFoundError,OSError) as exc:
        parser.exit(1,'Installation interrompue : '+str(exc)+'\n')


if __name__=='__main__':
    main()
