"""Exploration pharmacocinétique CYP distincte de la classification clinique V3.

Source primaire : classifieurs ADMET-AI (CYP Veith / Carbon-Mangels).
Source secondaire facultative : Deep-PK, seulement pour ses endpoints CYP explicites.
Jamais de gravité clinique ni de 'probabilité d'interaction' inférées.
"""
from __future__ import annotations

import math
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import combinations
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from cyp import INHIBITION, SUBSTRATE
from ddi_engine_v3 import normalized_substances
from ordonnance_v3 import Medicine, _catalog_identity
from french_rcp import _official_catalog

router = APIRouter(prefix='/api/ordonnance', tags=['Exploration CYP - IA'])

SCORE_SEUIL = 0.65  # seuil opérationnel exploratoire, NON validé cliniquement
CYP = tuple(INHIBITION)
SOURCE_ADMET = 'https://github.com/swansonk14/admet_ai'
SOURCE_DEEP = 'https://biosig.lab.uq.edu.au/deeppk/api_docs'
SOURCE_ICH = 'https://www.ema.europa.eu/en/scientific-guidelines/ich-m12-drug-interaction-studies'
_CACHE: dict[tuple[str, bool], tuple[float, dict]] = {}
_CACHE_LOCK = threading.RLock()
_CACHE_TTL = 3600
_MODEL_LOCK = threading.Lock()

class Request(BaseModel):
    medicaments: list[Medicine] = Field(min_length=2, max_length=8)
    inclure_deep_pk: bool = False


def _score(data: dict, endpoint: str | None) -> float | None:
    if not endpoint or not isinstance(data, dict):
        return None
    value = data.get(endpoint)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or not 0 <= value <= 1:
        return None
    return round(float(value), 4)


def _deep_class(value: Any) -> bool | None:
    """Deep-PK 'Predictions' is a class label, not a calibrated probability."""
    if not isinstance(value, str):
        return None
    v = re.sub(r'[_\s-]+', ' ', value.casefold()).strip()
    if re.match(r'^(non |not |inactive|negative|no\b|false\b)', v):
        return False
    if re.match(r'^(active\b|positive\b|yes\b|true\b|inhibitor\b|substrate\b)', v):
        return True
    return None


def deep_cyp(raw: dict | None) -> dict[tuple[str, str], dict]:
    """Read only CYP-specific predicted classes. Never interpret generic metabolism keys."""
    found: dict[tuple[str, str], dict] = {}
    if not isinstance(raw, dict):
        return found
    for key, val in raw.items():
        text = str(key).replace('_', ' ')
        if not re.search(r'\bPredictions\s*$', text, re.IGNORECASE):
            continue
        enzyme = next((x for x in CYP if re.search(re.escape(x), text, re.IGNORECASE)), None)
        if not enzyme:
            continue
        # The endpoint MUST explicitly say inhibitor/inhibition or substrate.
        low = text.casefold()
        role = ('inhibition' if re.search('inhibit', low) else
                'substrat' if re.search('substrat', low) else None)
        if not role:
            continue
        value = _deep_class(val)
        if value is not None:
            found[(enzyme,role)] = {'positif':value, 'libelle':str(val)[:80], 'endpoint':str(key)[:140]}
    return found


def _resolve(name: str, catalog) -> dict:
    from identity import identify
    from chemistry import canonical as canon_smiles
    from ddi_engine_v3 import clean
    input_name = name.strip()
    parts, origin = _catalog_identity(input_name, catalog)
    if len(parts) > 1:
        return {'nom':input_name, 'etat':'composition_multiple', 'message':
                'Spécialité à plusieurs substances actives : impossible d’attribuer un seul SMILES et un profil CYP global. Analyser séparément chaque substance.'}
    tries = []
    # Strip common salts from catalogue composition to improve PubChem lookup.
    if parts:
        forms = normalized_substances(parts)
        tries.extend(reversed(forms))
    tries.append(input_name)
    seen = set(); errs=[]
    for query in tries[:4]:
        if not query or clean(query) in seen: continue
        seen.add(clean(query))
        try:
            value = identify(query, online=os.getenv('ALLOW_PUBCHEM','1')=='1')
            smiles = value.get('smiles')
            if not smiles: continue
            smiles = canon_smiles(smiles)
            if len(smiles) > 1400: continue
            return {'nom':input_name, 'etat':'identifie', 'smiles':smiles,
                    'identite':value.get('name') or query, 'identification':value.get('source','source non précisée'),
                    'composition':parts, 'composition_source':origin, 'cid':value.get('cid')}
        except (ValueError, KeyError, TypeError) as exc:
            errs.append(type(exc).__name__)
        except Exception as exc:
            errs.append(type(exc).__name__)
    return {'nom':input_name, 'etat':'non_identifie',
            'composition':parts, 'composition_source':origin,
            'message':'Aucune structure vérifiable trouvée (PubChem hors ligne, nom ambigu ou spécialité non résolue). Pas de prédiction CYP attribuable.'}


def _infer_admet(smiles: str) -> tuple[dict, str]:
    if os.getenv('USE_ADMET_AI','1') != '1':
        return {}, 'ADMET-AI désactivé (USE_ADMET_AI=0)'
    # Re-use the actual model instance of the report, no fictitious model scores.
    from app import admet_ai
    with _MODEL_LOCK:
        output = admet_ai(smiles)
    if not output:
        return {}, 'ADMET-AI indisponible ou sans prédiction exploitable'
    return output, 'ADMET-AI exécuté'


def _infer_deep(smiles: str) -> tuple[dict, str]:
    if os.getenv('USE_DEEP_PK','0') != '1':
        return {}, 'Deep-PK désactivé (USE_DEEP_PK=0)'
    from fusion_api import deeppk
    result = deeppk(smiles=smiles)
    if result.get('status') != 'ok':
        return {}, str(result.get('message') or 'Deep-PK non disponible')[:170]
    parsed = deep_cyp(result.get('predictions'))
    return parsed, ('Deep-PK exécuté, endpoints CYP exploitables' if parsed else
                    'Deep-PK exécuté, aucun endpoint CYP inhibiteur/substrat explicite')


def _predict_one(record: dict, with_deep: bool) -> dict:
    result = dict(record)
    if record['etat'] != 'identifie':
        return result
    key = (record['smiles'], with_deep)
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit and time.monotonic()-hit[0] < _CACHE_TTL:
            result.update(hit[1]); result['cache']=True
            return result
    scores, ai_status = _infer_admet(record['smiles'])
    deep, deep_status = _infer_deep(record['smiles']) if with_deep else ({}, 'Non demandé')
    payload = {'admet': scores, 'deep': deep, 'statut_admet':ai_status, 'statut_deep':deep_status}
    # Do not save an empty failure in the cache: it can recover on next request.
    if scores or deep:
        with _CACHE_LOCK:
            if len(_CACHE)>180: _CACHE.clear()
            _CACHE[key] = (time.monotonic(),payload)
    result.update(payload)
    return result


def _role(info: dict, enzyme: str, role: str) -> dict:
    if info.get('etat') != 'identifie':
        return {'positif':False,'preuves':[],'discordance':False}
    endpoint = INHIBITION.get(enzyme) if role == 'inhibition' else SUBSTRATE.get(enzyme)
    score = _score(info.get('admet') or {}, endpoint)
    d = (info.get('deep') or {}).get((enzyme,role))
    proofs=[]
    if score is not None:
        proofs.append({'modele':'ADMET-AI','endpoint':endpoint,'valeur':score,
                       'positif':score >= SCORE_SEUIL,'source':SOURCE_ADMET,
                       'interpretation':'Score du classifieur (seuil exploratoire 0,65, non calibré cliniquement).'})
    if d is not None:
        proofs.append({'modele':'Deep-PK','endpoint':d['endpoint'], 'valeur':d['libelle'],
                       'positif':d['positif'], 'source':SOURCE_DEEP,
                       'interpretation':'Classe retournée par Deep-PK ; sans extrapoler son éventuelle probabilité.'})
    positive = any(x['positif'] for x in proofs)
    contradiction = len({x['positif'] for x in proofs}) > 1
    return {'positif':positive,'preuves':proofs,'discordance':contradiction}


def compare(records: list[dict]) -> list[dict]:
    """All pairwise CYP hypotheses, BOTH inhibition directions, no RCP severity."""
    alerts=[]
    for i,j in combinations(range(len(records)),2):
        # Two names resolving to the same canonical SMILES are a potential
        # duplicate of substance, NOT a metabolic interaction between compounds.
        if records[i].get('smiles') and records[i].get('smiles')==records[j].get('smiles'):
            continue
        for inhibitor,substrate in ((records[i],records[j]),(records[j],records[i])):
            for enzyme in CYP:
                inhib = _role(inhibitor,enzyme,'inhibition')
                subst = _role(substrate,enzyme,'substrat')
                if not (inhib['positif'] and subst['positif']): continue
                alerts.append({'a':inhibitor['nom'], 'b':substrate['nom'],
                    'enzyme':enzyme,'inhibiteur_potentiel':inhibitor['nom'],
                    'substrat_potentiel':substrate['nom'],
                    'statut':'hypothese_pharmacocinetique',
                    'divergence_modeles':inhib['discordance'] or subst['discordance'],
                    'inhibition':inhib['preuves'], 'substrat':subst['preuves'],
                    'interpretation':('L’inhibition potentielle peut modifier l’exposition du médicament parent '
                      'et la formation de ses métabolites actifs ou inactifs. Effet clinique, intensité et sens '
                      'du bénéfice/risque indéterminés sans données de dose, Ki, fraction métabolisée (fm), '
                      'transporteurs et validation expérimentale.'),
                    'references':[{'nom':'ADMET-AI', 'url':SOURCE_ADMET},
                                  {'nom':'Deep-PK (si exécuté)', 'url':SOURCE_DEEP},
                                  {'nom':'ICH M12 – interactions', 'url':SOURCE_ICH}]})
    return alerts


def explorer(payload: Request) -> dict:
    from fastapi import HTTPException
    from ddi_engine_v3 import clean
    keys=[clean(m.nom) for m in payload.medicaments]
    if len(keys)!=len(set(keys)):
        raise HTTPException(422,'Un même médicament a été saisi deux fois : vérifier les doublons avant de comparer les CYP.')
    if payload.inclure_deep_pk and len(payload.medicaments) > 4:
        return {'statut':'trop_de_medicaments_pour_deep_pk', 'message':
                'Deep-PK peut nécessiter des calculs distants longs. Désactive Deep-PK pour explorer 5 à 8 médicaments, ou réduis la sélection à 4.',
                'hypotheses':[], 'couverture':[]}
    medicines = payload.medicaments
    try:
        catalog = _official_catalog()
    except Exception:
        catalog = None
    raw: list[dict | None] = [None]*len(medicines)
    with ThreadPoolExecutor(max_workers=min(3,len(medicines))) as pool:
        futures = {pool.submit(_resolve,m.nom,catalog): i for i,m in enumerate(medicines)}
        for fut in as_completed(futures):
            idx=futures[fut]
            try: raw[idx]=fut.result()
            except Exception as exc:
                raw[idx]={'nom':medicines[idx].nom,'etat':'erreur_identification',
                          'message':'Service d’identité indisponible ('+type(exc).__name__+').'}
    evaluated=[]
    for raw_item in raw:
        try: evaluated.append(_predict_one(raw_item, payload.inclure_deep_pk))
        except Exception as exc:
            evaluated.append({**raw_item,'statut_admet':'Échec '+type(exc).__name__,
                              'statut_deep':'Non exécuté', 'admet':{}, 'deep':{}})
    alerts=compare(evaluated)
    statuses=[]
    for item in evaluated:
        stats = item.get('admet') or {}
        dp = item.get('deep') or {}
        statuses.append({'nom':item['nom'], 'etat':item['etat'],
             'identite':item.get('identite'), 'source_identification':item.get('identification'),
             'smiles':item.get('smiles'), 'message':item.get('message'),
             'admet':item.get('statut_admet','Non exécuté'), 'deeppk':item.get('statut_deep','Non demandé'),
             'cyp_admet_disponibles':sum(_score(stats,k) is not None for k in (*INHIBITION.values(),*SUBSTRATE.values())),
             'cyp_deeppk_disponibles':len(dp), 'cache':bool(item.get('cache'))})
    return {'version':'4.0-exploratoire','statut':'partiel','hypotheses':alerts,
            'nb_hypotheses':len(alerts),'nb_paires':len(medicines)*(len(medicines)-1)//2,
            'couverture':statuses,'seuil_exploratoire_admet':SCORE_SEUIL,
            'message':('Hypothèses CYP produites à partir de scores ADMET-AI réels et, sur demande, des classes Deep-PK disponibles. '
                       'Elles ne sont PAS des interactions cliniques classées, ni des probabilités d’interaction. '
                       'Absence de signal ≠ absence d’interaction. Aucune prédiction d’induction CYP, de transporteur, '
                       'de concentration ou de contribution fm n’est déduite ici. Les structures identiques ne sont pas comparées entre elles (doublon potentiel).'),
            'references':[{'nom':'ADMET-AI', 'url':SOURCE_ADMET},
                          {'nom':'ICH M12', 'url':SOURCE_ICH}]}

@router.post('/explorer-cyp')
def explorer_cyp(payload: Request):
    return explorer(payload)
