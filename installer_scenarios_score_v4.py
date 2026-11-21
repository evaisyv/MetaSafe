#!/usr/bin/env python3
"""Installer ciblé: A documentaire + RCP 5.1 + ADMET serveur + sélectivité prudente.
N'écrase ni les modèles ni les données; sauvegarde, vérifie puis remplace.
"""
from __future__ import annotations
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT=Path(__file__).resolve().parent
MARK='# MetaSafe v4 liaison du contexte ChEMBL/ADMET au score clinique'

def once(s, needle, replacement, name):
    if needle not in s:
        raise RuntimeError(f'{name}: ancre absente, aucune modification')
    return s.replace(needle,replacement,1)


def backend(src):
    if MARK in src: return src
    if 'pharma_safety_score_bridge' not in src or 'pharma_safety_auto_rcp' not in src:
        raise RuntimeError('Score clinique/RCP automatiques non installés dans pharma_safety.py')
    needle='''    try:
        return analyze(body)
    except ValueError as exc:'''
    change='''    try:
        result = analyze(body)
        from pharma_safety_score_enrich import remember
        remember(body.smiles, body.name, result)
        return result
    except ValueError as exc:'''
    return once(src,needle,change,'pharma_safety.py')+'\n'+MARK+'\n'


def rcp(src):
    if MARK in src:return src
    if not all(x in src for x in ('def compute(', 'class ScoreRequest(', 'def _official_sections(', 'def _sections(')):
        raise RuntimeError('Version RCP incompatible; aucun remplacement')
    src=once(src, '    similarity_pct: float | None = Field(default=None, ge=0, le=100)',
             '    similarity_pct: float | None = Field(default=None, ge=0, le=100)\n    smiles: str = Field(default="", max_length=1300)', 'ScoreRequest')
    src=once(src, "    heading = re.compile(r'^4\\.(\\d+)\\.\\s+.+$')", "    heading = re.compile(r'^((?:4|5)\\.\\d+)\\.\\s+.+$')", 'RCP HTML 5.1')
    src=once(src, "    wanted={'3','4','5','8'}", "    wanted={'4.3','4.4','4.5','4.8','5.1'}", 'RCP section 5.1')
    src=once(src, "            min_size = 90 if section=='8' else (22 if section=='5' else 40)",
             "            min_size = 90 if section=='4.8' else (22 if section=='4.5' else 40)", 'RCP min size')
    src=once(src,"            out['4.'+section] = max(candidates,key=len)[:120000]",
             "            out[section] = max(candidates,key=len)[:120000]",'RCP section map')
    src=once(src, "            if rid in ('4.3','4.4','4.5','4.8'):",
             "            if rid in ('4.3','4.4','4.5','4.8','5.1'):", 'RCP JSON 5.1')
    needle="    evidence,rcp=extract_rcp_evidence(selected,mode)"
    replacement='''    evidence,rcp=extract_rcp_evidence(selected,mode)
    from pharma_safety_score_enrich import enrich
    evidence, missing_criteria = enrich(evidence,selected,mode,body.smiles,body.name)
    if selected.get('sections',{}).get('5.1'):
        rcp['extrait_51']=selected['sections']['5.1'][:1100]
'''.rstrip()
    src=once(src,needle,replacement,'RCP preuve enrichie')
    needle="                   'rcp':rcp,'scenario_clinique':mode,'scenarios_precedents':body.scenario,"
    replacement="                   'rcp':rcp,'scenario_clinique':mode,'scenarios_precedents':body.scenario,\n                   'raisons_non_evaluees':missing_criteria,"
    src=once(src,needle,replacement,'RCP diagnostics')
    return src+'\n'+MARK+'\n'


def js(src):
    if 'MetaSafe score auto cible/ADMET V4' in src:return src
    if 'function rcpResult(res)' not in src or 'function scoreBox(score)' not in src:
        raise RuntimeError('Interface auto-score incompatible')
    src=once(src,
        "body:JSON.stringify({name,scenario:d.scenario,reference_name:candidate?.nom||'',",
        "body:JSON.stringify({name,scenario:d.scenario,smiles:d.structure_analysee||'',reference_name:candidate?.nom||'',",
        'RCP JS requête score')
    src=once(src, "  const items=rows.length?rows.map(r=>", "  const items=rows.length?rows.map(r=>", 'RCP JS score rows') if False else src
    src=once(src,
        "   <p class=\"mt-1\">${r.etat==='evalue'?`${esc(r.points_favorables)} / ${esc(r.poids)} points favorables · Indice de risque ${esc(r.risque)}`:'Non évalué — aucun point attribué'}</p>",
        "   <p class=\"mt-1\">${r.etat==='evalue'?`${esc(r.points_favorables)} / ${esc(r.poids)} points favorables · Indice de risque ${esc(r.risque)}`:'Non évalué — aucun point attribué'}</p>\n   ${r.etat!=='evalue'&&score?.raisons_non_evaluees?.[r.critere]?`<p class=\"text-amber-800 mt-1\">${esc(score.raisons_non_evaluees[r.critere])}</p>`:''}",
        'RCP JS ligne diagnostic')
    src=once(src,
        "  ${scoreBox(res)}\n  <details class=\"border rounded-lg p-3 text-sm\">",
        "  ${rcp.extrait_51?`<details class=\"border rounded-lg p-3 text-sm\"><summary class=\"cursor-pointer font-medium\">Mécanisme pharmacologique — RCP §5.1</summary><p class=\"text-xs mt-2 text-slate-700 whitespace-pre-wrap\">${esc(rcp.extrait_51)}</p></details>`:''}\n  ${scoreBox(res)}\n  <details class=\"border rounded-lg p-3 text-sm\">",
        'RCP JS RCP 5.1')
    src=once(src,
        "  if(result.scenario_clinique==='A' && result.scenarios_precedents==='B'){",
        "  if(result.scenario_clinique==='A' && ['B','C','partiel'].includes(result.scenarios_precedents)){",
        'RCP JS promotion scenario A')
    src=once(src,
        "      if(text)text.textContent='RCP direct identifié : l’analogie ChEMBL n’est plus utilisée pour le score. Le mécanisme et les comparateurs moléculaires restent à vérifier.';",
        "      if(text)text.textContent='RCP de la molécule elle-même retrouvé : scénario A pour la preuve clinique. Les mécanismes ou analogues proposés auparavant par ChEMBL restent à vérifier séparément; ils ne deviennent pas des données directes.';",
        'RCP JS explicite mode')
    src=once(src,
        "      if(title)title.textContent='A — Molécule documentée (RCP français)';",
        """      if(title)title.textContent='A — Molécule documentée (RCP français)';
      root?.querySelectorAll('h3').forEach(h=>{
        if(h.textContent.startsWith('Autres médicaments agissant sur la même cible'))h.textContent='Comparateurs ChEMBL — cible de l’analogue non confirmée pour cette molécule';
        if(h.textContent.startsWith('Analogue de référence'))h.textContent='Analogue structural exploratoire (mécanisme non transféré)';
      });""",
        'RCP JS distinguer analogues exploratoires')
    src=once(src,
        " const change=res.scenario_clinique==='A'&&res.scenarios_precedents==='B'",
        " const change=res.scenario_clinique==='A'&&['B','C','partiel'].includes(res.scenarios_precedents)",
        'RCP JS banner A')
    src=once(src,
        "  ${change}\n  <div class=\"border rounded-xl p-3 space-y-1 text-sm\">",
        "  ${change}\n  <div class=\"border rounded-xl p-3 space-y-1 text-sm\">",
        'RCP JS change') if False else src
    return src+'\n/* MetaSafe score auto cible/ADMET V4 */\n'


def install():
    files = {
        ROOT/'pharma_safety.py':backend,
        ROOT/'pharma_safety_auto_rcp.py':rcp,
        ROOT/'public'/'score_clinique_ui.js':js,
    }
    for p in [*files,ROOT/'pharma_safety_score_enrich.py',ROOT/'scoring_securite_clinique.py']:
        if not p.is_file(): raise RuntimeError('Fichier introuvable : '+str(p.relative_to(ROOT)))
    original={p:p.read_text(encoding='utf-8') for p in files}
    modified={p:fn(original[p]) for p,fn in files.items()}
    if modified==original:
        print('Correctif déjà installé : aucun remplacement.');return
    for p,s in modified.items():
        if p.suffix=='.py':compile(s,str(p),'exec')
    if shutil.which('node'):
        with tempfile.TemporaryDirectory() as t:
            x=Path(t)/'score.js'
            x.write_text(modified[ROOT/'public'/'score_clinique_ui.js'], encoding='utf-8')
            c=subprocess.run(['node','--check',str(x)],capture_output=True,text=True)
            if c.returncode:raise RuntimeError('JavaScript invalide : '+c.stderr[:500])
    stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    backup=ROOT/('sauvegarde_avant_score_v4_'+stamp)
    for p in files:
        dst=backup/p.relative_to(ROOT)
        dst.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(p,dst)
    changed=[]
    try:
        for p,s in modified.items():
            if s!=original[p]:
                p.write_text(s,encoding='utf-8');changed.append(p)
    except Exception:
        for p in changed:shutil.copy2(backup/p.relative_to(ROOT),p)
        raise
    print('Installation OK. Sauvegarde :',backup.name)
    print('RCP direct => A clinique, recueil §5.1, ADMET du cache serveur et selectivite avec essais strictement comparables.')
    print('Aucun module metabolite/Deep-PK/GLORYx/DDInter remplace.')

if __name__=='__main__':
    try:install()
    except (RuntimeError,OSError,SyntaxError) as e:sys.exit('INSTALLATION REFUSÉE : '+str(e))
