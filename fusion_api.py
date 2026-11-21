"""Connecteurs V2 proposés sur MetaSafe V5.4, chargés À LA DEMANDE.

Une panne externe ne bloque pas les fonctionnalités de MetaSafe. Aucun modèle
n'est déclaré exécuté si sa réponse n'est pas reçue. Les résultats ne valent
pas validation clinique.
"""
from __future__ import annotations
import os
import time
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from rdkit import Chem

router=APIRouter(prefix='/api/fusion',tags=['VIDAL × MetaSafe'])
_DEEP_PK_RESULT_CACHE = {}
_DEEP_PK_LOCK = threading.Lock()
_DEEP_PK_TTL_SECONDS = 3600


@router.get('/status')
def status():
    return {'admet_ai':os.getenv('USE_ADMET_AI','1')=='1',
            'deeppk':os.getenv('USE_DEEP_PK','0')=='1',
            'gloryx':os.getenv('USE_GLORYX','0')=='1',
            'bdpm':os.getenv('USE_FRENCH_RCP','0')=='1',
            'admetlab':os.getenv('USE_ADMETLAB3','0')=='1',
            'note':'Activation n’équivaut pas à calcul exécuté : voir réponse de chaque connecteur.'}

def valid_smiles(value:str)->str:
    if not value or len(value)>1400 or any(ord(c)<32 for c in value):
        raise HTTPException(422,'SMILES invalide ou trop long')
    molecule=Chem.MolFromSmiles(value)
    if molecule is None or molecule.GetNumHeavyAtoms()>180:
        raise HTTPException(422,'Structure non reconnue / hors limites de taille')
    return Chem.MolToSmiles(molecule,isomericSmiles=True)

@router.get('/deeppk')
def deeppk(smiles:str=Query(...,min_length=1,max_length=1500)):
    canonical=valid_smiles(smiles)
    if os.getenv('USE_DEEP_PK','0')!='1':
        return {'status':'disabled','message':'Mettre USE_DEEP_PK=1 dans .env pour appeler Deep-PK.','predictions':{}}
    with _DEEP_PK_LOCK:
        hit = _DEEP_PK_RESULT_CACHE.get(canonical)
        if hit and time.monotonic() - hit[0] < _DEEP_PK_TTL_SECONDS:
            return {'status':'ok','model':'Deep-PK','predictions':hit[1],
                    'source':'https://biosig.lab.uq.edu.au/deeppk/api_docs','cached':True}
    from extra_models import deep_pk, ExternalModelError, DeepPKPending
    try:
        results=deep_pk(canonical)
        with _DEEP_PK_LOCK:
            # Cache uniquement des prédictions exécutées, jamais les erreurs.
            if len(_DEEP_PK_RESULT_CACHE)>200:
                _DEEP_PK_RESULT_CACHE.clear()
            _DEEP_PK_RESULT_CACHE[canonical]=(time.monotonic(),results)
        return {'status':'ok','model':'Deep-PK','predictions':results,
                'source':'https://biosig.lab.uq.edu.au/deeppk/api_docs'}
    except DeepPKPending as exc:
        return {'status':'pending','model':'Deep-PK', 'job_id':exc.job_id,
                'retryable':True, 'retry_after_seconds':30,
                'message':'Calcul Deep-PK encore en cours. Cliquer sur « Réessayer Deep-PK » pour vérifier le même job, sans nouvelle soumission.',
                'predictions':{}}
    except ExternalModelError as exc:
        return {'status':'error','message':str(exc)[:360],'predictions':{}}

@router.get('/gloryx')
def gloryx(smiles:str=Query(...,min_length=1,max_length=1500)):
    canonical=valid_smiles(smiles)
    if os.getenv('USE_GLORYX','0')!='1':
        return {'status':'disabled','message':'Mettre USE_GLORYX=1 dans .env pour appeler GLORYx.','metabolites':[]}
    from gloryx_connector import gloryx as run_gloryx, GloryxError
    try:
        result=run_gloryx(canonical)
        return {'status':'ok','model':'GLORYx','metabolites':result,
                'source':'https://nerdd.univie.ac.at/gloryx/api'}
    except GloryxError as exc:
        return {'status':'error','message':str(exc)[:360],'metabolites':[]}

@router.get('/safety')
def safety(name: str=Query(...,min_length=2,max_length=120)):
    """Highest-priority DOCUMENTED risks of one verified medicinal product.

    A predicted toxicity never becomes a clinical contraindication here.
    """
    from regulatory_safety import extract_rcp, extract_fda
    from official_safety_signals import find_official_signals
    verified_signals = find_official_signals(name)
    from services import SourceError
    from french_rcp import get_rcp, profile_extract, safety_extract, cyp_mentions
    import unicodedata
    norm = ''.join(x for x in unicodedata.normalize('NFKD',name.casefold()) if not unicodedata.combining(x))
    # Common French/English generic-name variants. Actual product association
    # is still verified by french_rcp.get_rcp, not inferred from the suffix.
    more=[name]
    if norm.endswith('statin'):
        more.append(norm+'e')
    if norm.endswith('statine'):
        more.append(norm[:-1])
    more.extend({'acetaminophen':['paracetamol'], 'ibuprofen':['ibuprofene'],
                 'atorvastatin':['atorvastatine'], 'finasteride':['finasteride']}.get(norm,[]))
    rcp_error=None
    if os.getenv('USE_FRENCH_RCP','0')=='1':
        try:
            document=get_rcp(name,other_names=more)
            # Reconstruct the canonical public BDPM link using the CIS
            # returned for the selected product, not a guessed drug identity.
            cis=str(document.get('cis') or '')
            if cis.isdigit():
                document['url']=f'https://base-donnees-publique.medicaments.gouv.fr/medicament/{cis}/extrait'
            from clinical_rcp_review import review_rcp, additional_findings, enhance_profiles
            findings=extract_rcp(document)
            findings+=additional_findings(document,findings)
            revue=review_rcp(document)
            return {'status':'ok','origin':'rcp','official_alerts':verified_signals,'source':'RCP français (BDPM, via API tierce)',
                    'nom_specialite':document.get('drug'),'cis':document.get('cis'),
                    'date':document.get('date'),'url':document.get('url'),
                    'note':document.get('note'),'findings':findings,'revue_rcp':revue,
                    'profils':enhance_profiles(document,profile_extract(document)),
                    'alertes_rcp':safety_extract(document),
                    'cyp_mentions':cyp_mentions(document),
                    'sections_reviewed':['4.3','4.4','4.5','4.8'],
                    'disclaimer':'Extraits automatiques non exhaustifs, à relire dans le RCP de la spécialité sélectionnée. Aucune conclusion d’innocuité si liste vide. Il ne s’agit pas d’un avis ANSM récent.'}
        except (SourceError,KeyError,ValueError) as exc:
            rcp_error=str(exc)[:220]
    # Fallback uses only an exact generic-name FDA match as already implemented.
    from app import openfda
    candidates=[name]
    if norm.endswith('statine'):candidates.append(norm[:-1])
    if norm=='paracetamol':candidates.append('acetaminophen')
    for candidate in dict.fromkeys(candidates):
        try:
            result=openfda(candidate)
            if result.get('retrieved') and result.get('identity_confidence')=='nom générique égal':
                findings=extract_fda(result.get('label') or {},result.get('url'))
                return {'status':'partial','origin':'fda','official_alerts':verified_signals,'source':'FDA · notice américaine',
                        'nom_specialite':candidate,'cis':None,'date':None,
                        'url':result.get('url'),'findings':findings,
                        'message':'RCP français non récupéré : seule une notice FDA à nom générique exact est présentée.',
                        'rcp_error':rcp_error,
                        'disclaimer':'Ne pas transposer automatiquement les contre-indications américaines à une AMM française.'}
        except Exception:
            continue
    return {'status':'unavailable','origin':None,'findings':[],'official_alerts':verified_signals,
            'message':'Aucun RCP français ni notice FDA exacte vérifiable. Évaluation réglementaire non disponible : risque inconnu.',
            'rcp_error':rcp_error}


@router.get('/rcp')
def rcp(name:str=Query(...,min_length=2,max_length=120)):
    if os.getenv('USE_FRENCH_RCP','0')!='1':
        return {'status':'disabled','message':'Mettre USE_FRENCH_RCP=1 dans .env.','profils':{}}
    if any(ord(x)<32 for x in name):
        raise HTTPException(422,'Nom invalide')
    from french_rcp import get_rcp, profile_extract, safety_extract, cyp_mentions
    from services import SourceError
    try:
        d=get_rcp(name)
        from clinical_rcp_review import review_rcp, enhance_profiles
        return {'status':'ok','nom_specialite':d.get('drug'),'cis':d.get('cis'),
                'date':d.get('date'),'url':d.get('url'),'note':d.get('note'),
                'profils':enhance_profiles(d,profile_extract(d)),'revue_rcp':review_rcp(d),'alertes':safety_extract(d),
                'cyp_mentions':cyp_mentions(d),'source':'Base publique médicaments (via API tierce)'}
    except (SourceError, KeyError, ValueError) as exc:
        return {'status':'error','message':str(exc)[:340],'profils':{}}

class MetaboliteMerge(BaseModel):
    # Les structures sont comparées chimiquement, et non par leurs libellés.
    gloryx:list[dict[str,Any]]=Field(default_factory=list,max_length=150)

@router.post('/merge-metabolites')
def merge_metabolites(payload:MetaboliteMerge):
    from metabolite_display import build_metabolite_cards
    rows=[]
    for source, items in [('GLORYx',payload.gloryx)]:
        for item in items[:100]:
            if isinstance(item,dict):
                rows.append({'smiles':str(item.get('smiles') or '')[:1400],
                             'name':str(item.get('nom') or item.get('name') or 'Métabolite prédit')[:150],
                             'source':source,'reaction':str(item.get('reaction') or item.get('reaction_type') or '')[:180],
                             'rank':item.get('rank') if isinstance(item.get('rank'),int) else None,
                             'score':item.get('score') if isinstance(item.get('score'),(int,float)) else None})
    cards=build_metabolite_cards(rows,limit=150)
    return {'status':'ok','cards':cards,'count':len(cards),
            'note':'Fusion exacte par structure RDKit isomérique. Aucun rapprochement arbitraire des stéréoisomères ni des tautomères.'}
