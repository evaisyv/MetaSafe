"""MetaSafe : analyse documentaire d'ordonnance V2.

Chaque couple est évalué dans les RCP accessibles dans les deux sens.
Les classifications cliniques ne viennent QUE des fiches exactes vérifiées.
Les libellés de classes sont des indices pour revue humaine, pas des DDI certifiées.
"""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import combinations, product
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Literal

from ddi_engine_v3 import clean, classes_of, document_mentions, normalized_substances, CLASSES
from verified_serotonin_v3 import verified_pair
from rcp_structured_v3 import classified_from_rcp
from french_rcp import components, _official_catalog, normalized_names
from ordonnance_sim import _resolve_rcp, canonical
from ddi_evidence import known_interaction
from ddinter_local import lookup_pair as ddinter_lookup_pair, database_status as ddinter_database_status
from verified_interactions_v2 import fallback as verified_fallback

router=APIRouter(prefix='/api/ordonnance', tags=['Simulation ordonnance V2'])
Route=Literal['non_precisee','orale','injectable','cutanee','autre']

class Medicine(BaseModel):
    nom:str=Field(min_length=2,max_length=120)
    voie:Route='non_precisee'

class Prescription(BaseModel):
    medicaments:list[Medicine]=Field(min_length=2,max_length=8)

PRIORITY={'contre_indication':0,'deconseillee':1,'precaution':2,'prise_en_compte':3,
          'doublon':1,'surveillance_rcp':4,'conditionnelle':5,'mention_rcp':6,'non_evaluee':7}


def _active_from_rcp(rcp):
    return [clean(x) for x in (rcp.get('ingredients') or []) if x] if rcp else []


def _catalog_identity(name, catalog):
    """Résolution conservatrice : nom de spécialité exact/préfixe ou DCI exacte,
    seulement quand toutes les spécialités compatibles ont la même composition.
    """
    needle=clean(name)
    if not catalog or len(needle)<3:return [],'non_verifiee'
    rows=[]
    # Les formes et dosages sont ajoutés au nom de marque dans la BDPM.
    for item in catalog:
        if not isinstance(item,dict):continue
        title=clean(item.get('elementPharmaceutique') or '').strip()
        if not title:continue
        actives=components(item)
        if not actives:continue
        by_title=(title==needle or title.startswith(needle+' '))
        # Ne pas assimiler une composition multiple à la substance unique demandée.
        by_mono_dci=(len(actives)==1 and any(clean(a)==needle or
                     clean(a).startswith(needle+' ') for a in actives))
        if by_title or by_mono_dci:rows.append(tuple(sorted(set(actives))))
    if not rows:return [],'non_verifiee'
    if len(set(rows))>1:return [],'ambigue'
    return list(rows[0]),'catalogue_local'


def _identity(med,rcp,catalog):
    parts=_active_from_rcp(rcp)
    mode='rcp' if parts else 'nom_saisi_non_verifie'
    if not parts:
        parts,mode=_catalog_identity(med.nom,catalog)
    # Le DCI saisi peut être reconnu dans le dictionnaire de classes, mais cette
    # classification ne constitue pas une preuve de composition d'une spécialité.
    names=normalized_substances(parts or normalized_names(med.nom))
    if not names:names=[clean(med.nom)]
    return {'substances':parts,'termes':list(dict.fromkeys([*names,clean(med.nom),clean(canonical(med.nom))])),
            'classes':classes_of(parts or [canonical(med.nom)]),
            'mode':mode}


def _known_rule(a,b,id_a,id_b):
    """Conserver les règles cliniques déjà vérifiées sans en fabriquer de nouvelles."""
    a_names=normalized_substances(id_a['substances'] or [canonical(a.nom)])
    b_names=normalized_substances(id_b['substances'] or [canonical(b.nom)])
    # Explicitly sourced cases are separate from unclassified RCP text matches.
    verified=verified_pair(a_names,b_names,a.voie,b.voie)
    if verified:
        return verified
    found=[]
    for aa,bb in product(a_names[:4],b_names[:4]):
        for hit in known_interaction(aa,bb):
            found.append((hit,aa,bb))
    if not found:
        return verified_fallback(a_names,b_names,a.voie,b.voie)
    def level(hit):
        t=clean(hit.get('niveau',''))
        if 'contre indiquee' in t or 'contre indique' in t:return 'contre_indication'
        if 'deconseillee' in t or 'deconseille' in t or 'eviter' in t:return 'deconseillee'
        if 'precaution' in t:return 'precaution'
        return 'prise_en_compte'
    hit,aa,bb=min(found,key=lambda r:PRIORITY.get(level(r[0]),9))
    record={k:v for k,v in hit.items() if k!='pairs'}
    record['niveau']=level(hit)
    record['substances_impliquees']=[aa,bb]
    record['preuve']=str(record.get('preuve') or 'Source nominative vérifiée')
    # Une règle pour administration systémique ne peut pas être appliquée
    # automatiquement à une formulation cutanée.
    if a.voie=='cutanee' or b.voie=='cutanee':
        record['niveau']='conditionnelle'
        record['titre']='Signal clinique : voie d’administration à vérifier'
        record['detail']='Le signal documenté peut concerner des formes systémiques. La voie cutanée sélectionnée exige une vérification de la spécialité et de son RCP. '+str(hit.get('detail',''))
        record['preuve']=record['preuve']+' ; non transposé automatiquement à la voie cutanée'
    return record


def _mentions(a,b,id_a,id_b,rcp_a,rcp_b):
    evidence=[]
    for from_m,to_m,from_rcp,to_id in ((a,b,rcp_a,id_b),(b,a,rcp_b,id_a)):
        if not from_rcp:continue
        section=(from_rcp.get('sections') or {}).get('4.5') or {}
        text=section.get('text') or ''
        if not text:continue
        for row in document_mentions(text,to_id['termes'],to_id['classes'],limit=5):
            evidence.append({
                'rcp_de':from_m.nom,'specialite':from_rcp.get('drug'),
                'cis':from_rcp.get('cis'),'date':from_rcp.get('date'),
                'cache_perime':bool(from_rcp.get('cache_perime')),
                'rubrique':'4.5','url':from_rcp.get('url'),
                'interpretation':('Mention d’une CLASSE thérapeutique compatible avec une substance identifiée ; '
                                  'vérifier l’étendue de cette classe, la formulation, la gravité et le contexte du RCP.'
                                  if row['type_correspondance']=='classe' else
                                  'Mention de la substance ou spécialité repérée ; vérifier le passage complet et le niveau clinique.'),
                **row,
            })
    # Pas de doublons textuels par RCP ni d'assimilation RCP = preuve de DDI.
    seen=set();unique=[]
    for item in evidence:
        key=(item['cis'],clean(item['extrait']),item['type_correspondance'])
        if key not in seen:unique.append(item);seen.add(key)
    return unique[:8]


def _base_pair(a,b):
    return {'a':a.nom,'b':b.nom,'voie_a':a.voie,'voie_b':b.voie,'niveau':'non_evaluee',
            'titre':'Interaction non évaluée',
            'detail':'Aucune conclusion possible avec les sources disponibles. Une absence de résultat ne signifie PAS absence d’interaction.',
            'preuve':'Couverture documentaire partielle','mecanisme':'Non établi',
            'sources':[],'rcp_mentions':[]}


def _run(payload):
    medicines=payload.medicaments
    clean_names=[clean(canonical(m.nom)) for m in medicines]
    if len(clean_names)!=len(set(clean_names)):
        raise HTTPException(422,'Le même nom est présent plusieurs fois. Vérifier les doublons et formes pharmaceutiques.')
    resolved={}
    with ThreadPoolExecutor(max_workers=min(4,len(medicines))) as executor:
        futures={executor.submit(_resolve_rcp,m.nom,m.voie):i for i,m in enumerate(medicines)}
        for future in as_completed(futures):
            i=futures[future]
            try:resolved[i]=future.result()
            except Exception as exc:resolved[i]=(None,'Source RCP indisponible : '+type(exc).__name__)
    # Identification locale = distincte de la récupération des documents RCP.
    catalog=_official_catalog()
    ids={i:_identity(m,resolved[i][0],catalog) for i,m in enumerate(medicines)}
    coverage=[]
    for i,m in enumerate(medicines):
        rcp,error=resolved[i]
        section45=bool(rcp and (rcp.get('sections') or {}).get('4.5',{}).get('text'))
        coverage.append({'medicament':m.nom,'status':'trouve' if rcp else 'indisponible',
                         'specialite':rcp.get('drug') if rcp else None,
                         'cis':rcp.get('cis') if rcp else None,'url':rcp.get('url') if rcp else None,
                         'date':rcp.get('date') if rcp else None,
                         'rubrique45':section45,'substances':ids[i]['substances'],
                         'classes_reconnues':[CLASSES[c]['label'] for c in sorted(ids[i]['classes'])],
                         'identification':ids[i]['mode'],
                         'message':(rcp.get('note') or rcp.get('mode')) if rcp else error})
    pairs=[]
    for i,j in combinations(range(len(medicines)),2):
        a,b=medicines[i],medicines[j]
        record=_base_pair(a,b)
        # Doublons d'actifs uniquement si la composition de deux spécialités
        # a été effectivement identifiée ; aucun niveau de gravité inféré.
        common=(set(normalized_substances(ids[i]['substances']))
                &set(normalized_substances(ids[j]['substances'])))
        if common:
            record.update(niveau='doublon',titre='Substance active commune — doublon potentiel',
                detail='Les deux médicaments semblent partager une ou plusieurs substances actives. Vérifier les spécialités, doses et traitements prescrits ; la gravité ne peut être déduite automatiquement.',
                preuve='Composition identifiée par un RCP ou le catalogue local BDPM',
                substances_impliquees=sorted(common),
                sources=[{'nom':'BDPM — vérification des compositions',
                          'url':'https://base-donnees-publique.medicaments.gouv.fr/'}])
        known=None if common else _known_rule(a,b,ids[i],ids[j])
        # A structured RCP 4.5 category and its specific '+ substance/class'
        # entry are eligible for classification. Generic co-mentions are NOT.
        structured=(None if common else classified_from_rcp(
            (a,b),(ids[i],ids[j]),(resolved[i][0],resolved[j][0])))
        if known:
            record.update(known)
        elif structured:
            record.update(structured)
            if a.voie=='cutanee' or b.voie=='cutanee':
                record.update(niveau='conditionnelle',
                    titre='Vérifier la voie avant toute classification',
                    detail='Classification issue du RCP : vérifier si la spécialité et la voie cutanée sont concernées. '+structured['detail'])
        evidence=_mentions(a,b,ids[i],ids[j],resolved[i][0],resolved[j][0])
        if evidence:
            record['rcp_mentions']=evidence
            if not known and not common and not structured:
                kind='classe thérapeutique' if any(x['type_correspondance']=='classe' for x in evidence) else 'substance'
                record.update(niveau='mention_rcp',titre='Mention RCP à interpréter',
                              detail=f'Mention explicite de {kind} dans un RCP (rubrique 4.5). Le moteur ne déduit pas automatiquement une contre-indication ni une conduite thérapeutique de ce texte.',
                              preuve='Extrait RCP à lire dans son contexte')
        # DDInter is an independent research signal: never overwrite RCP/clinical niveau.
        # Only use ingredients verified from a RCP or unequivocal local BDPM catalog.
        ddinter_names_a = normalized_substances(ids[i]['substances']) if ids[i]['mode'] in {'rcp', 'catalogue_local'} else []
        ddinter_names_b = normalized_substances(ids[j]['substances']) if ids[j]['mode'] in {'rcp', 'catalogue_local'} else []
        record['ddinter'] = ddinter_lookup_pair(ddinter_names_a, ddinter_names_b)
        record['ddinter_identite'] = ('verifiee' if ddinter_names_a and ddinter_names_b else 'non_verifiee')
        record['evaluation_documentaire']='rubriques_4_5_disponibles' if coverage[i]['rubrique45'] and coverage[j]['rubrique45'] else 'couverture_incomplete'
        record['identification_deux_medicaments']=bool(ids[i]['substances'] and ids[j]['substances'])
        pairs.append(record)
    pairs.sort(key=lambda r:PRIORITY.get(r['niveau'],99))
    classified=sum(r['niveau'] in {'contre_indication','deconseillee','precaution','prise_en_compte'} for r in pairs)
    mentioned=sum(r['niveau']=='mention_rcp' for r in pairs)
    # A cumulative signal must not be construed as an extra individual DDI.
    agents=[m.nom for i,m in enumerate(medicines) if 'serotoninergiques' in ids[i]['classes']]
    cumul=({'titre':'Cumul de substances sérotoninergiques',
            'detail':'Plusieurs substances ayant des effets sérotoninergiques sont saisies simultanément. Le risque global doit être évalué médicalement ; ne pas additionner des probabilités de modèle.',
            'medicaments':agents, 'sources':[{'nom':'RCP tramadol, section 4.5','url':'https://base-donnees-publique.medicaments.gouv.fr/medicament/64171551/extrait'},
                                             {'nom':'RCP venlafaxine, section 4.5','url':'https://base-donnees-publique.medicaments.gouv.fr/medicament/62129888/extrait'}]}
           if len(agents)>=3 else None)
    return {'version':'3.0','paires':pairs,'nb_medicaments':len(medicines),'nb_paires':len(pairs),
            'nb_alertes_documentees':classified,'nb_mentions_rcp':mentioned,
            'nb_non_evaluees':sum(r['niveau']=='non_evaluee' for r in pairs),
            'nb_surveillance_rcp':sum(r['niveau']=='surveillance_rcp' for r in pairs),
            'alerte_cumulative':cumul,
            'nb_paires_rcp_complets':sum(r['evaluation_documentaire']=='rubriques_4_5_disponibles' for r in pairs),
            'couverture':coverage,'ddinter_statut':ddinter_database_status(),
            'nb_paires_signalees_ddinter':sum(bool(p['ddinter']) for p in pairs),
            'statut':'partiel',
            'message':('Aide à la lecture des RCP et règles exactes sourcées, NON validateur d’ordonnances. '
                       'Les classifications affichées proviennent uniquement de rubriques structurées ou de cas nominativement vérifiés. Les mentions isolées restent à interpréter. '
                       'DDInter est affiché à part comme signal non réglementaire ; les niveaux Major/Moderate/Minor ne sont pas des contre-indications françaises. Absence de signal ≠ absence de risque.'),
            'references':[{'nom':'BDPM — données françaises','url':'https://base-donnees-publique.medicaments.gouv.fr/'}]}

@router.post('/analyser')
def analyser(payload:Prescription):
    return _run(payload)

@router.post('/enrichir-rcp')
def enrichir_rcp(payload:Prescription):
    data=_run(payload)
    return {'couverture':data['couverture'],
            'mentions':[{'a':p['a'],'b':p['b'],**m} for p in data['paires'] for m in p['rcp_mentions']],
            'message':data['message']}
