"""MetaSafe — récupération automatique des RCP de la BDPM et score académique.

Source intermédiaire : API Médicaments FR (réutilisation tierce des données BDPM).
Extraction déterministe et volontairement prudente, pas une validation clinique.
Une rubrique non exploitable reste ABSENTE du calcul, jamais mise à zéro.
"""
from __future__ import annotations

from html import unescape
from html.parser import HTMLParser
import re
import time
import unicodedata
from typing import Any

import requests
from fastapi import APIRouter
from pydantic import BaseModel, Field
from scoring_securite_clinique import evaluer_securite_clinique, PreuveInexploitable

API = 'https://medicaments-api.giygas.dev'
ALLOWED_CIS = re.compile(r'^\d{8}$')


class ScoreRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    scenario: str = Field(default='A', max_length=12)
    reference_name: str = Field(default='', max_length=120)
    reference_id: str = Field(default='', max_length=30)
    similarity_pct: float | None = Field(default=None, ge=0, le=100)
    smiles: str = Field(default="", max_length=1300)


class RCPUnavailable(Exception):
    pass


def _norm(value: Any) -> str:
    value = unicodedata.normalize('NFKD', str(value or '').casefold())
    value = ''.join(c for c in value if not unicodedata.combining(c))
    return re.sub(r'\s+', ' ', value).strip()


def _safe_name(value: str) -> str:
    name = re.sub(r'\s+', ' ', value.strip())
    if len(name) < 2 or len(name) > 100 or not re.fullmatch(r"[\wÀ-ÿ'\- .()]+", name, re.UNICODE):
        raise RCPUnavailable('Nom non exploitable pour la recherche BDPM.')
    return name


def _request(path: str, *, params=None, getter=None) -> Any:
    get = getter or requests.get
    try:
        response = get(API + path, params=params, timeout=(5, 14),
                       headers={'Accept': 'application/json', 'User-Agent': 'MetaSafeAcademicPrototype/1.0'})
        response.raise_for_status()
        return response.json()
    except requests.HTTPError as exc:
        code = getattr(getattr(exc,'response',None),'status_code',None)
        raise RCPUnavailable('BDPM (API tierce) : HTTP ' + str(code or '?')) from exc
    except (requests.RequestException, ValueError, TypeError) as exc:
        raise RCPUnavailable('BDPM (API tierce) : réponse inaccessible/invalide ('+type(exc).__name__+')') from exc


def _effective_name(name: str) -> str:
    """Remove only *explicit* common pharmaceutical-salt wording for DCI lookups.

    We still check every candidate's composition, never assume a trade-name match.
    """
    n = _norm(name)
    for prefix in ('chlorhydrate de ', 'chlorhydrate d\'', 'hydrochloride de ',
                   'bromhydrate de ', 'sulfate de ', 'phosphate de '):
        if n.startswith(prefix):
            n = n[len(prefix):]
            break
    for suffix in (' hydrochloride', ' hydrochlorid', ' chlorhydrate', ' hydrobromide',
                   ' sulfate', ' phosphate', ' monohydrate', ' dihydrate'):
        if n.endswith(suffix):
            n = n[:-len(suffix)]
            break
    return n.strip()


def _substance_label(entry: dict) -> str:
    """The BDPM APIs expose composition names as substance OR denominationSubstance."""
    return _norm(entry.get('substance') or entry.get('denominationSubstance')
                 or entry.get('denomination_substance') or '')


def _contains_active(substance: str, active: str) -> bool:
    # Whole words: reject SERTRALINE-OTHER-PRODRUG and accidental substrings.
    return bool(re.search(r'(?<![a-z])' + re.escape(active) + r'(?![a-z])', substance))


def _first_party_match(row: dict, name: str) -> bool:
    """Accept verified monocomponent products, including brand/generic and salt forms."""
    wanted = _effective_name(name)
    if not wanted:
        return False
    title = _norm(row.get('elementPharmaceutique') or row.get('denomination') or '')
    if not title:
        return False
    # A combination with multiple strengths, '+' or '/' must never be accepted.
    head = title.split(',', 1)[0]
    pre_dose = re.split(r'\d', head, maxsplit=1)[0]
    if '/' in pre_dose or '+' in head:
        return False
    composition = row.get('composition') or []
    if isinstance(composition, list) and composition:
        substances = [_substance_label(x) for x in composition if isinstance(x, dict)]
        substances = [s for s in substances if s]
        if substances:
            # The same active ingredient can appear across dosage presentations.
            if not all(_contains_active(s, wanted) for s in substances):
                return False
            return True
        # Incomplete composition schema: accept only direct DCI title, NOT brand.
    return bool(re.match(r'^' + re.escape(wanted) + r'(?=\s|,|\d|$)', title))


def _candidate_rows(payload: Any) -> list[dict]:
    """Search /v1/medicaments and /v1/generiques have different shapes."""
    if isinstance(payload, dict):
        for key in ('data', 'medicaments', 'results'):
            if isinstance(payload.get(key), list):
                return [r for r in payload[key] if isinstance(r, dict)]
        return []
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)]
    return []


def _collect_candidates(name: str, *, getter=None) -> tuple[list[dict], list[str]]:
    """Find all safe specialties by DCI, then generic groups (incl. brand-name drugs)."""
    active = _effective_name(name)
    results = {}; errors = []

    def add(row: dict):
        cis = str(row.get('cis') or '').strip()
        if ALLOWED_CIS.fullmatch(cis) and _first_party_match(row, active):
            previous = results.get(cis)
            # Prefer records with composition if two search methods returned same CIS.
            if previous is None or (len(row.get('composition') or []) >
                                     len(previous.get('composition') or [])):
                results[cis] = row

    for query in dict.fromkeys([active, _norm(name)]):
        try:
            payload = _request('/v1/medicaments', params={'search': query}, getter=getter)
            for row in _candidate_rows(payload): add(row)
        except RCPUnavailable as exc:
            errors.append(f'recherche spéciale : {exc}')

    # Generic groups link branded specialty names to their active substance.
    # Also useful if the exact search matched only discontinued or broken RCPs.
    try:
        groups = _request('/v1/generiques', params={'libelle': active}, getter=getter)
        for group in _candidate_rows(groups)[:100]:
            libelle = _norm(group.get('libelle') or '')
            if not _contains_active(libelle, active):
                continue
            # Explicit combination groups must not introduce a mixed product.
            if ' + ' in libelle.split(' - ', 1)[0] or '/' in libelle.split(' - ',1)[0]:
                continue
            for row in _candidate_rows(group.get('medicaments') or [])[:80]:
                add(row)
    except RCPUnavailable as exc:
        errors.append(f'groupes génériques : {exc}')

    def order(row):
        title = _norm(row.get('elementPharmaceutique') or '')
        # True monocomponent generic preferred to an arbitrary group brand.
        return (int('commercialis' in _norm(row.get('etatComercialisation'))),
                int('active' in _norm(row.get('statusAutorisation'))),
                int(title.startswith(active+' ')),
                int(bool(row.get('composition'))))

    return sorted(results.values(), key=order, reverse=True), errors


class _PageText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0
    def handle_starttag(self, tag, attrs):
        if tag in ('script','style','noscript'):
            self.skip += 1
        elif not self.skip and tag in ('p','br','li','tr','td','th','div','section','h1','h2','h3','h4','h5','h6'):
            self.parts.append('\n')
    def handle_endtag(self, tag):
        if tag in ('script','style','noscript'):
            self.skip = max(0,self.skip-1)
        elif not self.skip and tag in ('p','tr','section','div','h1','h2','h3','h4','h5','h6'):
            self.parts.append('\n')
    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def _official_sections(html: str) -> dict[str, str]:
    """Conservative parsing of the official BDPM RCP text, never the notice.

    The public page includes navigation headings, so reject short nav-only spans.
    """
    if not isinstance(html, str) or len(html) < 500:
        return {}
    parser = _PageText()
    parser.feed(html[:2500000]); parser.close()
    lines = [re.sub(r'\s+',' ', x).strip() for x in ''.join(parser.parts).split('\n')]
    lines = [x for x in lines if x]
    if not any('resume des caracteristiques du produit' in _norm(x) for x in lines):
        return {}
    heading = re.compile(r'^((?:4|5)\.\d+)\.\s+.+$')
    headings = []
    for i, line in enumerate(lines):
        m = heading.match(_norm(line))
        if m:
            headings.append((m.group(1),i))
    out = {}
    wanted={'4.3','4.4','4.5','4.8','5.1'}
    for section in wanted:
        candidates=[]
        for key, start in headings:
            if key!=section:
                continue
            # Stop at the first next real RCP heading, e.g. 4.6 after 4.5.
            next_heading=next((idx for _,idx in headings if idx>start),len(lines))
            text='\n'.join(lines[start+1:next_heading]).strip()
            min_size = 90 if section=='4.8' else (22 if section=='4.5' else 40)
            if min_size <= len(text) <= 160000:
                candidates.append(text)
        if candidates:
            out[section] = max(candidates,key=len)[:120000]
    return out if '4.8' in out and ('4.3' in out or '4.4' in out) else {}


def _official_rcp(cis: str, active: str, *, getter=None) -> dict | None:
    """Try the ANSM BDPM public page if the third-party structured RCP is 404.

    A page with unknown structure or no extractable 4.8 is never used to score.
    """
    if not ALLOWED_CIS.fullmatch(cis):
        return None
    get = getter or requests.get
    url = f'https://base-donnees-publique.medicaments.gouv.fr/medicament/{cis}/extrait'
    try:
        res = get(url, timeout=(4,9), headers={'Accept':'text/html',
                    'User-Agent':'MetaSafeAcademicPrototype/1.1'})
        res.raise_for_status()
        raw = res.text
    except (requests.RequestException, AttributeError, ValueError):
        return None
    secs = _official_sections(raw)
    if not secs:
        return None
    # Validate that the RCP contains the actual substance name (not just a generic link).
    # The candidate CIS itself was independently checked against the API's composition.
    early = '\n'.join(secs.get(x,'')[:1600] for x in ('4.3','4.4','4.5','4.8'))
    if not _contains_active(_norm(raw[:150000]),_effective_name(active)):
        return None
    return {'cis':cis, 'source':'BDPM officielle · page HTML',
            'miseAJour':None,'sections':[{'id':key, 'contenu':txt, 'titre':key} for key,txt in secs.items()]}


def find_rcp(name: str, *, getter=None) -> dict:
    name = _safe_name(name)
    active = _effective_name(name)
    matches, errors = _collect_candidates(name, getter=getter)
    if not matches:
        diagnostic=' ; '.join(errors[:2]) if errors else 'aucune correspondance de composition'
        raise RCPUnavailable('Aucune spécialité mono-substance vérifiée pour '+name+' ('+diagnostic+').')
    errors_rcp=[]
    start_time = time.monotonic()
    # Use multiple verified specialties, as some RCPs return a cached negative 404.
    for row in matches[:10]:
        if time.monotonic() - start_time > 25:
            break  # Reserve time for the authoritative BDPM fallback.
        cis = str(row['cis'])
        try:
            doc = _request('/v1/medicaments/'+cis+'/rcp', getter=getter)
            if not isinstance(doc,dict) or str(doc.get('cis')) != cis:
                errors_rcp.append('CIS '+cis+' : document JSON incohérent');continue
            sec = _sections(doc)
            if '4.8' not in sec or not ('4.3' in sec or '4.4' in sec):
                errors_rcp.append('CIS '+cis+' : document sans rubriques cliniques');continue
            return {'document':doc, 'specialite':row, 'sections':sec,
                    'url':f'https://base-donnees-publique.medicaments.gouv.fr/medicament/{cis}/extrait'}
        except RCPUnavailable as exc:
            errors_rcp.append('CIS '+cis+' : '+str(exc))
    # Official public site fallback, still with composition-verified CIS.
    for row in matches[:3]:
        if time.monotonic() - start_time > 55:
            break
        cis = str(row['cis'])
        doc = _official_rcp(cis, active, getter=getter)
        if not doc:
            continue
        return {'document':doc, 'specialite':row, 'sections':_sections(doc),
                'url':f'https://base-donnees-publique.medicaments.gouv.fr/medicament/{cis}/extrait'}
    raise RCPUnavailable('RCP non récupéré pour les spécialités vérifiées ; '
                         + ' ; '.join(errors_rcp[:3])
                         + ' ; source officielle HTML également non exploitable.')


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True); self.bits=[]
    def handle_starttag(self,tag,attrs):
        if tag in ('p','li','br','tr','th','td','div','h2','h3','h4','h5'):
            self.bits.append('\n')
    def handle_data(self,data):
        self.bits.append(data)


def _html_text(source: Any) -> str:
    parser=_Text()
    parser.feed(str(source or '')[:300000])
    parser.close()
    return '\n'.join(' '.join(s.split()) for s in ''.join(parser.bits).split('\n') if s.strip())


def _sections(doc:dict) -> dict[str,str]:
    rows=doc.get('sections') or []
    result={}
    if isinstance(rows,list):
        for row in rows:
            if not isinstance(row,dict): continue
            rid=str(row.get('id') or '').strip()
            if rid in ('4.3','4.4','4.5','4.8','5.1'):
                content=_html_text(row.get('contenu') or '')
                if content: result[rid]=content
    return result

# Dictionnaire STRICTEMENT méthodologique : classification interne choisie par
# les auteurs du projet (pas un grade inscrit dans le RCP). Ne pas inférer
# une fréquence d'après la seule mention d'un effet.
EVENTS = [
    ('torsades de pointes', 'potentiellement_fatal'),
    ('syndrome de stevens-johnson', 'grave'),
    ('nécrolyse épidermique toxique', 'potentiellement_fatal'),
    ('syndrome sérotoninergique', 'grave'),
    ('agranulocytose', 'grave'),
    ('insuffisance hépatique', 'grave'),
    ('hépatite fulminante', 'potentiellement_fatal'),
    ('convulsions', 'grave'),
    ('hémorragie gastro-intestinale', 'grave'),
    ('hyponatrémie', 'modere'),
    ('allongement de l’intervalle qt', 'grave'),
    ('allongement de l intervalle qt', 'grave'),
    ('nausées', 'modere'),
    ('vomissements', 'modere'),
    ('diarrhée', 'modere'),
    ('céphalées', 'leger'),
    ('somnolence', 'leger'),
    ('insomnie', 'leger'),
    ('tremblements', 'modere'),
    ('vertiges', 'leger'),
    ('sécheresse buccale', 'leger'),
]
FREQUENCIES = [
    ('très fréquent','tres_frequent'),('fréquent','frequent'),
    ('peu fréquent','peu_frequent'),('très rare','tres_rare'),('rare','rare'),
    ('fréquence indéterminée','indeterminee'),('fréquence inconnue','indeterminee'),
]


def _adverse(section: str) -> list[dict]:
    """Ne scorer que les termes retrouvés explicitement en 4.8, avec contexte.

    Fréquence indéterminée si elle n'est pas associable à une rubrique/ligne.
    Cette extraction est une APPROXIMATION et la provenance est montrée.
    """
    lines=section.splitlines(); found=[]; seen=set(); current_frequency='indeterminee'
    for line in lines:
        norm=_norm(line)
        # Les titres des tableaux peuvent spécifier la fréquence des lignes suivantes.
        for label,category in FREQUENCIES:
            normalized=_norm(label)
            if re.match(r'^'+re.escape(normalized)+r'\b',norm):
                current_frequency=category
                break
        for term, severity in EVENTS:
            nterm=_norm(term)
            match=re.search(r'(?<![a-z])'+re.escape(nterm)+r'(?![a-z])',norm)
            if not match or nterm in seen:
                continue
            # Ne pas convertir une phrase explicitement négative en événement.
            preceding=norm[max(0,match.start()-65):match.start()]
            if re.search(r'\b(?:absence de|aucun|aucune|non observe|non constate|sans)\b',preceding):
                continue
            freq = current_frequency if len(norm)<240 else 'indeterminee'
            found.append({'terme':term,'gravite':severity,'frequence':freq,
                          'extrait':line[:300], 'section':'4.8', 'gravite_de': 'barème MetaSafe, non grade RCP'})
            seen.add(nterm)
    # La classification de la gravité est une convention de projet ; signaler toujours.
    ranked={'potentiellement_fatal':4,'grave':3,'modere':2,'leger':1}
    return sorted(found,key=lambda x:ranked[x['gravite']],reverse=True)[:6]


def extract_rcp_evidence(pack:dict, scenario:str='A') -> tuple[dict,dict]:
    sec=pack['sections']; row=pack['specialite']; doc=pack['document']
    cis=str(row['cis']); rcp_url=pack['url']
    provenance = ('page officielle BDPM' if str(doc.get('source') or '').startswith('BDPM officielle') else 'API tierce de réutilisation BDPM')
    source=f"BDPM RCP CIS {cis} ({provenance}), mise à jour : {str(doc.get('miseAJour') or 'non précisée')[:40]} ; {rcp_url}"
    proof='analogue' if scenario=='B' else 'directe'
    evidence={}; excerpts=[]
    ev=_adverse(sec.get('4.8') or '')
    if str(doc.get('source') or '').startswith('BDPM officielle · page HTML'):
        for event in ev:
            event['frequence']='indeterminee'  # tableaux HTML aplatis : colonne non attribuable avec certitude
    if ev:
        evidence['evenements_cliniques']={'source':source,'preuve':proof,'evenements':ev}
        excerpts.extend({'rubrique':'4.8','element':x['terme'],'extrait':x['extrait']} for x in ev[:3])
    ci=_norm(sec.get('4.3','')); warn=_norm(sec.get('4.4',''))
    flags=[]
    if ci and any(x in ci for x in ('contre-indiqu','contre indiqu','hypersensibilite','ne doit pas etre')):
        flags.append('contre_indication_population')
        excerpts.append({'rubrique':'4.3','element':'Contre-indications présentes','extrait':sec['4.3'][:260]})
    if warn:
        if any(x in warn for x in ('risque de suicide','syndrome serotoninergique','hemorragie','convulsion','allongement de l intervalle qt')):
            flags.append('mise_en_garde_grave')
        else:
            flags.append('precaution_simple')
        excerpts.append({'rubrique':'4.4','element':'Mises en garde présentes','extrait':sec['4.4'][:260]})
    if flags:
        evidence['contre_indications_precautions']={'source':source,'preuve':proof,'signaux':flags}
    ddi=_norm(sec.get('4.5',''))
    levels=[]
    if re.search(r'associations?\s+contre.indique',ddi):
        levels.append('contre_indication')
    elif re.search(r'associations?\s+deconseille',ddi):
        levels.append('association_deconseillee')
    elif re.search(r'(precautions? d.emploi|surveillance clinique)',ddi):
        levels.append('precaution_emploi')
    elif re.search(r'interactions?\s+(?:avec|medicamenteus)',ddi) and len(ddi)>180:
        levels.append('a_prendre_en_compte')
    if levels:
        evidence['interactions_cliniques']={'source':source,'preuve':proof,'referentiel':'RCP','niveaux':levels}
        excerpts.append({'rubrique':'4.5','element':'Catégorie interaction décrite','extrait':sec['4.5'][:260]})
    metadata={'cis':cis,'specialite':row.get('elementPharmaceutique'),
              'commercialisation':row.get('etatComercialisation'),
              'mise_a_jour':doc.get('miseAJour'), 'source':doc.get('source'),
              'url':rcp_url, 'extraits':excerpts[:8],
              'statut':'rcp_recupere',
              'limites':'Extraction automatique par règles ; la concordance nom/composition BDPM ne vérifie pas chimiquement le SMILES ; gravité attribuée par convention du projet, fréquence seulement quand lisible ; données d’une spécialité donnée et non de toutes les présentations.'}
    return evidence, metadata


def compute(body: ScoreRequest, *, getter=None, ddi_lookup=None) -> dict:
    if body.scenario not in ('A','B','C','partiel','indisponible'):
        return {'statut':'indisponible','message':'Scénario de départ non reconnu.'}
    if body.scenario=='C' and not body.name.strip():
        return {'statut':'profil_cible_sans_score','message':'Cible seule : score clinique moléculaire non pertinent.'}
    problems=[]; selected=None; mode='A'
    # Chercher impérativement le RCP de la molécule d'origine avant l'analogue.
    try:
        selected=find_rcp(body.name,getter=getter)
        mode='A'
    except RCPUnavailable as exc:
        problems.append('Molécule saisie : '+str(exc))
    if selected is None and body.scenario=='B' and body.reference_name and body.reference_id and body.similarity_pct is not None and body.similarity_pct>=70:
        try:
            selected=find_rcp(body.reference_name,getter=getter)
            mode='B'
        except RCPUnavailable as exc:
            problems.append('Analogue : '+str(exc))
    if selected is None:
        return {'statut':'source_indisponible','score_securite_100':None,
                'message':'Aucun RCP d’identité suffisamment vérifiée n’a pu être exploité automatiquement.',
                'diagnostic':problems[:2],'source':'BDPM via API Médicaments FR'}
    evidence,rcp=extract_rcp_evidence(selected,mode)
    from pharma_safety_score_enrich import enrich
    evidence, missing_criteria = enrich(evidence,selected,mode,body.smiles,body.name)
    if selected.get('sections',{}).get('5.1'):
        rcp['extrait_51']=selected['sections']['5.1'][:1100]
    # Complément DDInter uniquement lorsque le RCP 4.5 n'a pas fourni un classement.
    if 'interactions_cliniques' not in evidence and ddi_lookup:
        lookup=ddi_lookup(body.name if mode=='A' else body.reference_name)
        counts=(lookup or {}).get('niveaux') or {}
        levels=[k for k in ('Major','Moderate','Minor') if isinstance(counts.get(k),int) and counts[k]>0]
        if levels:
            evidence['interactions_cliniques']={'source':'DDInter local (paires documentées ; aucune CI chez un patient déduite)',
                'preuve':'directe' if mode=='A' else 'analogue', 'referentiel':'DDInter','niveaux':levels}
    try:
        result=evaluer_securite_clinique(mode,evidence,
             identifiant_analogue=body.reference_id if mode=='B' else None,
             similarite_analogue=(body.similarity_pct/100 if mode=='B' else None))
    except PreuveInexploitable as exc:
        return {'statut':'erreur_calcul','score_securite_100':None,'message':str(exc),'rcp':rcp}
    result.update({'valeur':result['score_securite_100'],
                   'rcp':rcp,'scenario_clinique':mode,'scenarios_precedents':body.scenario,
                   'raisons_non_evaluees':missing_criteria,
                   'criteres_sources':list(evidence),
                   'message':('Score académique calculé automatiquement depuis un RCP identifié ; interprétation NON clinique.'
                              if result['score_securite_100'] is not None else
                              'RCP trouvé automatiquement, mais critères encore insuffisants pour une note sur 100.'),
                   'diagnostic':problems[:1] if mode=='B' else [],
                   'limites':'Seules les rubriques effectivement interprétées comptent. Le score n’évalue pas un patient réel, l’exposition ni le bénéfice-risque. Une note favorable ne prouve pas l’innocuité.'})
    return result


def attach(router:APIRouter, ddi_lookup=None):
    @router.post('/score-automatique-rcp')
    def score_automatique_rcp(payload:ScoreRequest):
        return compute(payload,ddi_lookup=ddi_lookup)

# MetaSafe v4 liaison du contexte ChEMBL/ADMET au score clinique
