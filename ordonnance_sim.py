"""Simulation pédagogique générale: comparaison systématique des médicaments saisis.

Interroge les RCP français (BDPM via API tierce) et cherche, dans les deux sens,
les mentions explicites des substances de l'autre médicament, y compris marques
et sels simples. Ne prétend pas disposer d'une base DDI exhaustive, ni déduire
une contre-indication d'un simple nom détecté dans une rubrique.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import combinations
from typing import Literal
import re
import time
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from french_rcp import get_rcp, norm, normalized_names, readable_markup, components, fetch_rcp_by_cis, _official_catalog
from services import fetch
try:
    from ddi_evidence import known_interaction
except ImportError:
    def known_interaction(a, b): return []

router = APIRouter(prefix='/api/ordonnance', tags=['Simulation d ordonnance'])
Root = 'https://medicaments-api.giygas.dev/v1/medicaments'
Source = 'https://base-donnees-publique.medicaments.gouv.fr/medicament/'
Route = Literal['non_precisee', 'orale', 'injectable', 'cutanee', 'autre']

class Medicine(BaseModel):
    nom: str = Field(min_length=2, max_length=120)
    voie: Route = 'non_precisee'
class Prescription(BaseModel):
    medicaments: list[Medicine] = Field(min_length=2, max_length=8)

ALIASES = {
    'fluoxetine':'fluoxetine', 'fluoxétine':'fluoxetine',
    'atorvastatin':'atorvastatine', 'tramadol hydrochloride':'tramadol',
    'fusidic acid':'acide fusidique', 'sodium fusidate':'acide fusidique',
    'acetaminophen':'paracetamol', 'aspirin':'acide acetylsalicylique',
    'ibuprofen':'ibuprofene', 'metformin':'metformine',
}

def canonical(name):
    clean = norm(name)
    return ALIASES.get(clean, clean)

def _text_names(name):
    names={canonical(name), norm(name)}
    names.update(normalized_names(name))
    names.update(canonical(x) for x in normalized_names(name))
    return {x for x in names if len(x)>=5}

def _brand_candidates(name, route):
    """Non-identical fallback: search a named branded medicine by exact name prefix.
    No inference that other brands / dosages are equivalent.
    """
    # Local official catalog if previously imported: avoids costly live searches.
    local = _official_catalog()
    if local:
        matches=local
    else:
        try:
            data=fetch(Root, {'search':name})
        except Exception:
            return []
        matches = data if isinstance(data,list) else data.get('data',[]) if isinstance(data,dict) else []
    key=norm(name)
    out=[]
    for d in matches:
        if not isinstance(d,dict) or not d.get('cis'): continue
        label=norm(d.get('elementPharmaceutique',''))
        if not (label==key or label.startswith(key+' ')):
            continue
        form=' '.join(d.get('voiesAdministration') or [])
        if route not in ('non_precisee','autre') and form:
            normalized=norm(form)
            ok= ('oral' in normalized) if route=='orale' else ('cutan' in normalized) if route=='cutanee' else any(p in normalized for p in ('inject','intravein','intramuscul','sous cutan'))
            if not ok: continue
        out.append(d)
    return out[:6]

def _rcp_by_cis(drug):
    cis=str(drug['cis'])
    data=fetch_rcp_by_cis(cis)
    sections={}
    for s in data.get('sections') or []:
        if isinstance(s,dict) and s.get('id'):
            sections[str(s['id'])]={'text':readable_markup(s.get('contenu') or ''),'title':s.get('titre') or ''}
    if not sections: raise ValueError('RCP sans rubriques lisibles')
    return {'cis':cis,'drug':drug.get('elementPharmaceutique'), 'date':data.get('miseAJour'), 'cache_perime':bool(data.get('_cache_perime')),
            'sections':sections,'ingredients':components(drug),
            'url':f'{Source}{cis}/extrait', 'mode':'Spécialité exacte (nom commercial)'}

def _resolve_rcp_cached(name, route):
    # This resolver should not silently map one combination to a different specialty.
    candidates=_brand_candidates(name,route)
    for d in candidates:
        try:return _rcp_by_cis(d)
        except Exception:pass
    rcp=get_rcp(name)
    return {'cis':str(rcp['cis']), 'drug':rcp.get('drug'), 'date':rcp.get('date'),
            'sections':rcp.get('sections') or {}, 'ingredients':[],
            'url':f'{Source}{rcp["cis"]}/extrait','mode':'Recherche du principe actif (spécialité représentative)',
            'note':rcp.get('note')}

def _resolve_rcp(name, route):
    try:
        return _resolve_rcp_cached(canonical(name), route), None
    except Exception as exc:
        return None, ('RCP indisponible ou spécialité non identifiée : '+str(exc)[:170])

def _alias_from_ingredient(ingredient):
    # Remove only obvious salt/formulation fragments. A salt is not silently asserted identical.
    s=norm(ingredient)
    parts={s}
    for suffix in (' chlorhydrate',' bromhydrate',' sodique',' potassique',' calcique', ' trihydrate',' monohydrate'):
        if suffix in s:
            stem=s.split(suffix)[0].strip()
            if len(stem)>5:parts.add(stem)
    return parts

def _aliases(med, rcp):
    aliases=_text_names(med.nom)
    if rcp:
        for ingredient in rcp.get('ingredients') or []:
            aliases |= _alias_from_ingredient(ingredient)
    # Match only drug identifiers (not vague functional words).
    return sorted({x for x in aliases if len(x)>4},key=len,reverse=True)

def _mentions(section_text, aliases):
    """Return short VERBATIM French excerpts; search uses accent-insensitive matching."""
    chunks=[]
    for line in (section_text or '').splitlines():
        if not line.strip():continue
        # RCP may be a large flattened paragraph: split at punctuation,
        # keep the actual original text (accents and capitalisation intact).
        chunks.extend(re.split(r'(?<=[.;])\s+(?=[A-ZÀ-ÖØ-Ý])',line))
    found=[]
    for chunk in chunks:
        for alias in aliases:
            if re.search(r'(?<![a-z0-9])'+re.escape(alias)+r'(?![a-z0-9])',norm(chunk)):
                excerpt=chunk.strip()
                if len(excerpt)>600:
                    excerpt=excerpt[:600].rstrip()+'…'
                if excerpt not in found:found.append(excerpt)
                break
        if len(found)>=3:break
    return found

def _sourced_evidence(a, b, rcp_a, rcp_b):
    evidence=[]
    for source_med,target_med,source_rcp,target_rcp in ((a,b,rcp_a,rcp_b),(b,a,rcp_b,rcp_a)):
        if not source_rcp:continue
        section=(source_rcp.get('sections') or {}).get('4.5',{})
        text=section.get('text') or ''
        if not text:continue
        excerpts=_mentions(text,_aliases(target_med,target_rcp))
        if not excerpts:continue
        for excerpt in excerpts:
            evidence.append({
                'rcp_de':source_med.nom, 'specialite':source_rcp.get('drug'),
                'cis':source_rcp.get('cis'),'date':source_rcp.get('date'),
                'rubrique':'4.5', 'extrait':excerpt,
                'url':source_rcp.get('url'),
                'interpretation':'Mention explicite repérée dans le RCP ; niveau clinique à confirmer dans le contexte complet.'
            })
    return evidence[:5]

def _known(a,b):
    hits=known_interaction(canonical(a),canonical(b))
    if not hits:return None
    hit=hits[0].copy()
    lv=norm(hit.get('niveau',''))
    hit['niveau']=('contre_indication' if 'contre indiqu' in lv else 'deconseillee' if ('deconseill' in lv or 'eviter' in lv) else 'precaution' if 'precaution' in lv else 'prise_en_compte')
    return hit

def _default_pair(a,b):
    return {'a':a.nom,'b':b.nom,'voie_a':a.voie,'voie_b':b.voie,
            'niveau':'non_evaluee','titre':'Interaction non évaluée',
            'detail':'Les sources accessibles ne permettent pas de conclure à propos de cette association. Cela ne signifie PAS absence de risque.',
            'mecanisme':'Non établi','preuve':'Couverture documentaire partielle','sources':[], 'rcp_mentions':[]}

def validate_drugs(meds):
    clean=[canonical(x.nom) for x in meds]
    if len(clean)!=len(set(clean)):raise HTTPException(422,'Le même nom est présent plusieurs fois.')

@router.post('/analyser')
def analyser(payload:Prescription):
    meds=payload.medicaments
    validate_drugs(meds)
    resolved={}
    with ThreadPoolExecutor(max_workers=3) as pool:
        future={pool.submit(_resolve_rcp,m.nom,m.voie):i for i,m in enumerate(meds)}
        for f in as_completed(future): resolved[future[f]]=f.result()
    coverage=[]
    for i,m in enumerate(meds):
        rcp,error=resolved[i]
        coverage.append({'medicament':m.nom,'status':'trouve' if rcp else 'indisponible',
                         'specialite':rcp.get('drug') if rcp else None,
                         'cis':rcp.get('cis') if rcp else None,
                         'date':rcp.get('date') if rcp else None,
                         'url':rcp.get('url') if rcp else None,
                         'message':rcp.get('note') or rcp.get('mode') if rcp else error})
    pairs=[]
    for i,j in combinations(range(len(meds)),2):
        a,b=meds[i],meds[j]
        pair=_default_pair(a,b)
        known=_known(a.nom,b.nom)
        if known:pair.update(known)
        evidence=_sourced_evidence(a,b,resolved[i][0],resolved[j][0])
        if evidence:
            pair['rcp_mentions']=evidence
            if not known:
                pair.update(niveau='mention_rcp',titre='Interaction mentionnée dans un RCP',
                            detail='Une ou plusieurs mentions de cette association ont été retrouvées dans un RCP. Consulter le passage et les conditions : une mention seule ne détermine pas la gravité.',
                            preuve='RCP français, rubrique 4.5 — extrait à interpréter')
        pairs.append(pair)
    priority={'contre_indication':0,'deconseillee':1,'precaution':2,'prise_en_compte':3,'mention_rcp':4,'non_evaluee':5}
    pairs.sort(key=lambda x:priority.get(x['niveau'],9))
    documented=sum(x['niveau'] in ('contre_indication','deconseillee','precaution','prise_en_compte') for x in pairs)
    return {'paires':pairs,'nb_medicaments':len(meds),'nb_paires':len(pairs),
            'nb_alertes_documentees':documented,'nb_mentions_rcp':sum(x['niveau']=='mention_rcp' for x in pairs),
            'nb_non_evaluees':sum(x['niveau']=='non_evaluee' for x in pairs),
            'couverture':coverage, 'statut':'partiel',
            'message':'Analyse documentaire (RCP français) et interactions vérifiées limitées. Les niveaux ne sont pas déduits d’une simple mention. Une absence de détection ne valide jamais une ordonnance.',
            'references':[{'nom':'BDPM — France','url':'https://base-donnees-publique.medicaments.gouv.fr/'}]}

@router.post('/enrichir-rcp')
def enrichir_rcp(payload:Prescription):
    # Kept for compatibility with older versions of the frontend.
    result=analyser(payload)
    mentions=[]
    for pair in result['paires']:
        for item in pair.get('rcp_mentions',[]):
            mentions.append({'a':pair['a'],'b':pair['b'],**item})
    return {'couverture':result['couverture'],'mentions':mentions,'message':result['message']}
