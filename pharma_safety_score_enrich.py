"""Branchements conservateurs des preuves déjà calculées dans MetaSafe.

RCP BDPM: événements/CI/DDI (dans le connecteur existant) et éventuel effet de classe
explicite en 4.4 avec mode d'action confirmé en 5.1.
ChEMBL: rapport on/off SEULEMENT dans un même essai humain mesurant la même grandeur.
ADMET-AI: résultats précédemment calculés dans le cache SERVEUR, jamais un score client.

Un endpoint absent / non interprétable reste manquant; aucune propriété sûre par défaut.
"""
from __future__ import annotations
from collections import defaultdict
import math
import re
import threading
import time
import unicodedata
from rdkit import Chem

_TTL = 7200
_MAX = 100
_MUTEX = threading.Lock()
_CONTEXT = {}
_ADMET_ENDPOINTS = ('hERG', 'AMES', 'DILI', 'ClinTox', 'Carcinogens_Lagunin')


def _canonical(smiles: str) -> str:
    if not smiles or len(smiles) > 1300:
        return ''
    m = Chem.MolFromSmiles(smiles)
    return Chem.MolToSmiles(m, isomericSmiles=True) if m else ''


def remember(smiles: str, name: str, result: dict):
    """Contexte issu du calcul ChEMBL serveur, lié à la structure exacte."""
    key = _canonical(smiles)
    if not key or not isinstance(result, dict):
        return
    with _MUTEX:
        now = time.monotonic()
        for k in list(_CONTEXT):
            if now - _CONTEXT[k][0] > _TTL:
                del _CONTEXT[k]
        if len(_CONTEXT) >= _MAX:
            del _CONTEXT[next(iter(_CONTEXT))]
        _CONTEXT[key] = (now, str(name or '').casefold(), result)


def context(smiles: str, name: str) -> dict | None:
    key = _canonical(smiles)
    if not key:
        return None
    with _MUTEX:
        record = _CONTEXT.get(key)
        if not record or time.monotonic() - record[0] > _TTL:
            return None
        # Nom de la recherche conservé pour limiter les associations hasardeuses.
        if record[1] != str(name or '').casefold():
            return None
        return record[2]


def _norm(s):
    x = unicodedata.normalize('NFKD', str(s or '').casefold())
    return ''.join(c for c in x if not unicodedata.combining(c))


def _class_signal(sections: dict, provenance: str):
    """Uniquement effet de classe explicite, et mode d'action dans RCP §5.1.

    Même un RCP avec une cible identifiée ne prouve pas automatiquement un RISQUE de classe.
    """
    moa = str(sections.get('5.1') or '')
    warnings = str(sections.get('4.4') or '')
    if not moa or not warnings:
        return None, 'RCP 5.1 ou 4.4 absent : risque mécanistique non qualifiable.'
    # Expression de mécanisme pharmacologique effectivement présente dans le RCP.
    moa_low = _norm(moa)
    if not re.search(r'\b(inhibiteur|antagoniste|agoniste|modulateur|bloqueur|inhibition|blocage)\b', moa_low):
        return None, '5.1 disponible mais mécanisme moléculaire non identifié automatiquement.'
    # Conserver uniquement des contextes où le document attribue EXPLICITEMENT
    # un risque à une classe, pas une simple liste de risques du médicament.
    lines = re.split(r'[\n\r]+|(?<=[.!?])\s+(?=[A-ZÀ-Ý])', warnings)
    candidates = []
    class_words = ('effet de classe','risque de classe','les isrs','des isrs',
                   'les inhibiteurs selectifs', 'les inhibiteurs de ',
                   'les antagonistes', 'les agonistes', 'de cette classe',
                   'medicaments de cette classe', 'avec les autres inhibiteurs')
    risk_words = ('risque', 'hemorrag', 'serotoninerg', 'toxicit', 'convulsion',
                  'cardia', 'syncope', 'hypotension', 'suicid', 'qt', 'grave')
    for line in lines:
        low = _norm(line).strip()
        if any(t in low for t in class_words) and any(t in low for t in risk_words):
            candidates.append(line.strip())
    if not candidates:
        return None, 'Aucun effet indésirable attribué explicitement à la classe dans le RCP 4.4.'
    passage = candidates[0][:340]
    low = _norm(passage)
    # Choix de projet, basé sur gravité explicite; jamais une mesure de fréquence.
    high = ('mortel','fatal','suicide','hemorragie grave','syndrome serotoninergique',
            'torsades','convulsion','arret cardiaque', 'grave')
    level = 'eleve_documente' if any(x in low for x in high) else 'modere_documente'
    return ({'source': f'{provenance} · §§ 4.4 et 5.1 · {passage}',
             'preuve': 'classe_meme_mecanisme', 'meme_cible_et_action': True,
             'niveau': level}, None)


def _selectivity_evidence(record: dict | None):
    """Ne jamais calculer de ratio à partir de Ki/Kd/IC50 mélangés ou d'essais différents."""
    data = (record or {}).get('selectivite') or {}
    on = data.get('sur_cible') or []
    off = data.get('autres_cibles') or []
    if not on or not off:
        return None, 'Mesures ChEMBL sur cible et hors cible non disponibles.'
    for a in on:
        if not isinstance(a, dict) or not a.get('essai'):
            continue
        typ, assay = a.get('type'), a.get('essai')
        try:
            v_on = float(a['valeur_nm'])
        except (KeyError, TypeError, ValueError):
            continue
        if not (math.isfinite(v_on) and v_on > 0):
            continue
        tests = defaultdict(list)
        for b in off:
            if not isinstance(b, dict) or b.get('essai') != assay or b.get('type') != typ:
                continue
            tid = b.get('cible_id')
            if not tid or tid == a.get('cible_id'):
                continue
            try:
                v = float(b['valeur_nm'])
            except (ValueError, KeyError, TypeError):
                continue
            if math.isfinite(v) and v > 0:
                tests[tid].append(v)
        if len(tests) >= 3:
            min_off = min(min(v) for v in tests.values())
            ratio = min_off / v_on
            return ({'source': f'ChEMBL bioactivité · essai {assay} · {typ} (nM) · {len(tests)} cibles hors cible',
                     'preuve': 'directe', 'essais_comparables': True,
                     'protéines_humaines': True, 'nb_autres_cibles_testees': len(tests),
                     'ratio_selectivite': round(ratio, 6)}, None)
    return None, 'Données ChEMBL disponibles, mais pas ≥3 cibles hors cible comparables dans le même essai et sur la même grandeur.'


def _cached_admet(smiles: str, name: str):
    """Réutiliser les données d'ADMET-AI issues de /api/report, pas les recalculer en parallèle."""
    import app as metasafe_app
    if not getattr(metasafe_app, 'USE_ADMET', False):
        return {}
    key_sm = _canonical(smiles)
    if not key_sm:
        return {}
    for candidate in dict.fromkeys((name, name.casefold(), smiles)):
        try:
            cache_key = metasafe_app._report_cache_key(candidate, metasafe_app.ONLINE, metasafe_app.USE_ADMET, True)
            hit = metasafe_app.CACHE.get(cache_key)
            if not hit or not isinstance(hit, tuple) or len(hit) < 2:
                continue
            report = hit[1]
            reported_smiles = ((report.get('identite') or {}).get('smiles') or '')
            if _canonical(reported_smiles) != key_sm:
                continue
            if not isinstance(report.get('admet_endpoints'), dict):
                continue
            return report['admet_endpoints']
        except (AttributeError, KeyError, ValueError, TypeError):
            continue
    return {}


def _admet_evidence(smiles: str, name: str):
    try:
        endpoints = _cached_admet(smiles, name)
    except (ImportError, AttributeError):
        endpoints = {}
    items=[]
    for name in _ADMET_ENDPOINTS:
        value = endpoints.get(name)
        if isinstance(value, bool) or not isinstance(value,(float,int)):
            continue
        v = float(value)
        if math.isfinite(v) and 0 <= v <= 1:
            items.append({'nom':name,'score':v,'probabilite_evenement_adverse_verifiee':True})
    if len(items) < 2:
        return None, 'Moins de deux endpoints toxicologiques ADMET-AI calculés et vérifiés dans le cache serveur de cette structure.'
    return ({'source':'ADMET-AI (sorties originales du rapport MetaSafe, modèle local, endpoints classification)',
             'preuve':'modele', 'endpoints':items}, None)


def enrich(evidence: dict, pack: dict, scenario: str, smiles: str, name: str):
    """Ne modifie pas les critères cliniques du RCP; ajoute les preuves disponibles."""
    out = dict(evidence)
    diagnostics = {}
    sections = pack.get('sections') or {}
    url = pack.get('url') or 'BDPM : RCP sélectionné'
    rec = context(smiles, name)
    record = None
    if rec:
        record = (rec.get('molecule_etudiee') if scenario=='A' else
                  rec.get('donnees_analogue_reference'))
    if scenario=='A':
        class_ev, reason = _class_signal(sections, url)
        if class_ev:
            out['risque_cible_classe']=class_ev
        else:
            diagnostics['risque_cible_classe']=reason
    else:
        diagnostics['risque_cible_classe']='Analogie : effet de classe non transposé sans vérification du mécanisme commun.'

    select, reason = _selectivity_evidence(record)
    if select:
        if scenario=='B':select['preuve']='analogue'
        out['selectivite'] = select
    else:
        diagnostics['selectivite'] = reason

    prediction, reason = _admet_evidence(smiles, name)
    if prediction:
        out['toxicite_predite']=prediction
    else:
        diagnostics['toxicite_predite'] = reason
    return out, diagnostics
