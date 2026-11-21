"""Recherche documentaire DECIMER à déclenchement explicite seulement.

N'attribue jamais la littérature d'un analogue à la structure OCR. Les RCP sont
ceux de spécialités précises, vérifiées en composition par french_rcp.get_rcp.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import french_rcp as fr
from chemistry import canonical
from services import fetch, SourceError

router = APIRouter(prefix='/api/ocr', tags=['DECIMER — RCP et études avec consentement'])


class DocumentationRequest(BaseModel):
    name: str = Field(min_length=2, max_length=110)
    smiles: str = Field(min_length=1, max_length=1500)
    consent: bool = False
    candidate_is_exact: bool = False


def _validate(data: DocumentationRequest):
    # This endpoint is not an identity oracle; the user accepts which name to
    # search. Never use a guessed name to replace the analysed structure.
    if not data.consent:
        raise HTTPException(403, 'Consentement requis avant toute recherche documentaire externe.')
    name = data.name.strip()
    if not name or any(ord(c) < 32 for c in name) or '<' in name or '>' in name:
        raise HTTPException(422, 'Nom non utilisable pour la recherche documentaire.')
    try:
        smiles = canonical(data.smiles)
    except (ValueError, TypeError):
        raise HTTPException(422, 'SMILES invalide.')
    return name, smiles


def _rcp(name: str) -> dict[str, Any]:
    try:
        document = fr.get_rcp(name)
    except (SourceError, KeyError, ValueError) as exc:
        return {'status':'not_retrieved', 'message': 'Données RCP françaises non disponibles pour le nom sélectionné : aucune spécialité correspondante vérifiée ou source indisponible. Ce résultat ne prouve PAS une absence de commercialisation.', 'error':str(exc)[:175]}
    sections = document.get('sections') or {}
    selected = []
    for code, title in [('4.1','Indications'),('4.3','Contre-indications'),('4.4','Mises en garde'),('4.5','Interactions'),('4.8','Effets indésirables'),('5.2','Pharmacocinétique')]:
        item = sections.get(code) or {}
        body = str(item.get('text') or '').strip()
        if body:
            selected.append({'code':code, 'title':title, 'excerpt':body[:850] + ('…' if len(body)>850 else '')})
    return {'status':'found', 'speciality':document.get('drug'), 'cis':document.get('cis'),
            'date':document.get('date'), 'url':document.get('url'), 'note':document.get('note'),
            'sections':selected, 'profils':fr.profile_extract(document), 'alertes':fr.safety_extract(document),
            'disclaimer':'RCP d’une spécialité particulière : vérifier dose, voie, forme et indication. Extraits limités, consulter le document complet.'}


def _trials(name: str) -> dict[str, Any]:
    url = 'https://clinicaltrials.gov/search?intr='+quote(name, safe='')
    try:
        result = fetch('https://clinicaltrials.gov/api/v2/studies', {'query.intr':name, 'pageSize':12})
        studies = (result or {}).get('studies') or []
        hits = []
        target = fr.norm(name)
        # Filter text-search hits by named intervention; a mention in the
        # abstract/title alone is not evidence of tested intervention.
        for study in studies:
            proto=study.get('protocolSection') or {}
            arms=(proto.get('armsInterventionsModule') or {}).get('interventions') or []
            interventions=[str(x.get('name') or '') for x in arms if isinstance(x,dict)]
            if not any(fr.norm(term)==target or fr.norm(term).startswith(target+' ') or fr.norm(term).endswith(' '+target) for term in interventions):
                continue
            ident=proto.get('identificationModule') or {}
            state=proto.get('statusModule') or {}
            nct=str(ident.get('nctId') or '')
            if not nct.startswith('NCT'):
                continue
            hits.append({'id':nct, 'title':ident.get('briefTitle'),
                        'status':state.get('overallStatus'),
                        'url':'https://clinicaltrials.gov/study/'+quote(nct,safe=''),
                        'interventions':interventions[:5]})
            if len(hits)>=5:break
        return {'status':'found' if hits else 'none_verified_in_first_results', 'items':hits, 'url':url,
                'message':'Essais dont l’intervention nommée correspond au nom recherché. Résultats limités aux premières fiches ; absence de résultat ≠ absence d’essais.'}
    except (SourceError, ValueError, TypeError, KeyError) as exc:
        return {'status':'unavailable','items':[], 'url':url,
                'message':'ClinicalTrials.gov inaccessible ; données d’essais non disponibles.', 'error':str(exc)[:140]}


def _literature(name: str) -> dict[str, Any]:
    # Bibliographic leads: neither proof of efficacy nor exact chemical match.
    query = f'"{name}" AND (clinical trial OR pharmacokinetics OR toxicology)'
    url = 'https://europepmc.org/search?query='+quote(query, safe='')
    try:
        data=fetch('https://www.ebi.ac.uk/europepmc/webservices/rest/search',
                   {'query':query,'format':'json','pageSize':5,'resultType':'lite'})
        records=(data.get('resultList') or {}).get('result') or []
        items=[]
        for row in records[:5]:
            if not row.get('title'):continue
            pmid = str(row.get('pmid') or '')
            items.append({'title':row.get('title'), 'year':row.get('pubYear'),
                          'url':'https://pubmed.ncbi.nlm.nih.gov/'+quote(pmid,safe='')+'/' if pmid else url,
                          'nature':'référence bibliographique à contrôler'})
        return {'status':'found' if items else 'not_found','items':items,'url':url,
                'message':'Références bibliographiques exploratoires : identité de la substance et pertinence clinique à confirmer.'}
    except (SourceError, ValueError, TypeError, KeyError) as exc:
        return {'status':'unavailable','items':[], 'url':url,
                'message':'Recherche Europe PMC indisponible.', 'error':str(exc)[:140]}


@router.post('/documentation')
def documentation(req: DocumentationRequest):
    name, smiles = _validate(req)  # Absolutely no source query without consent.
    from os import getenv
    if getenv('USE_FRENCH_RCP','0')!='1':
        rcp = {'status':'disabled', 'message':'Connecteur français désactivé : USE_FRENCH_RCP=1 dans .env.'}
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1=pool.submit(_trials,name);f2=pool.submit(_literature,name)
            trials=f1.result();literature=f2.result()
    else:
        with ThreadPoolExecutor(max_workers=3) as pool:
            f0=pool.submit(_rcp,name);f1=pool.submit(_trials,name);f2=pool.submit(_literature,name)
            rcp=f0.result();trials=f1.result();literature=f2.result()
    return {'status':'ok', 'queried_name':name, 'smiles':smiles, 'consent_used':True,
            'candidate_is_exact':req.candidate_is_exact,
            'identity_note':('Nom proposé pour la structure OCR ; vérifier la reconnaissance et la DCI.' if req.candidate_is_exact else
                             'Nom d’un ANALOGUE sélectionné. Les références ne concernent pas nécessairement la structure initialement reconnue par DECIMER.'),
            'rcp':rcp, 'trials':trials, 'literature':literature,
            'no_documentation_notice':'Données non disponibles : molécule non identifiée, absence de spécialité correspondante dans la base consultée ou source indisponible. Impossible de conclure à une non-commercialisation sur cette seule recherche.'}
