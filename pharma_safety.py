"""MetaSafe: chemin molécules documentées / read-across à 70 % / cible fournie.

Données de ChEMBL : annotations mécanistiques, similarités et signaux de retrait/boxed.
DDInter local : seulement en cas de correspondance exacte de nom.
PAS de calcul de sécurité clinique à partir d'une absence de résultat.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote
import math
import time
import os
import re
import sqlite3
import unicodedata
from typing import Any

import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from rdkit import Chem, DataStructs
from rdkit.Chem import AllChem

router = APIRouter(prefix='/api/pharma-safety', tags=['Sécurité comparative · non clinique'])
BASE = 'https://www.ebi.ac.uk/chembl/api/data'
SIMILARITY_MIN = 70  # Seuil choisi pour la découverte, PAS un niveau de preuve biologique.
MAX_ANALOGS = 10
MAX_COMPARATORS = 8


class SafetyInput(BaseModel):
    smiles: str = Field(min_length=1, max_length=1300)
    name: str = Field(default='', max_length=180)
    target: str = Field(default='', max_length=120)
    action: str = Field(default='', max_length=60)


class SourceUnavailable(RuntimeError):
    pass


def canonical_smiles(smiles: str) -> str:
    if any(ord(ch) < 32 for ch in smiles):
        raise ValueError('Caractères de contrôle dans le SMILES')
    mol = Chem.MolFromSmiles(smiles)
    if mol is None or not 1 <= mol.GetNumHeavyAtoms() <= 180:
        raise ValueError('Structure chimique non reconnue ou hors limites')
    return Chem.MolToSmiles(mol, isomericSmiles=True)


def _name(s: Any) -> str:
    t = unicodedata.normalize('NFKD', str(s or '').casefold())
    return re.sub(r'\s+', ' ', ''.join(c for c in t if not unicodedata.combining(c))).strip()


def _valid_id(value: Any) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r'CHEMBL[0-9]{1,12}', value))


def _phase(value: Any) -> int:
    try:
        return int(float(value))
    except (ValueError, TypeError):
        return -1


def _pct(value: Any) -> float | None:
    try:
        result = float(str(value).replace('%', '').strip())
        return result if math.isfinite(result) and 0 <= result <= 100 else None
    except (ValueError, TypeError):
        return None


def _rdkit_similarity(reference: str, other: str) -> float | None:
    try:
        from rdkit import RDLogger
        RDLogger.DisableLog('rdApp.warning')
        a = Chem.MolFromSmiles(reference)
        b = Chem.MolFromSmiles(other)
        if a is None or b is None:
            return None
        fa = AllChem.GetMorganGenerator(radius=2, fpSize=2048).GetFingerprint(a)
        fb = AllChem.GetMorganGenerator(radius=2, fpSize=2048).GetFingerprint(b)
        return round(DataStructs.TanimotoSimilarity(fa, fb)*100, 1)
    except Exception:
        return None


@lru_cache(maxsize=400)
def _chembl_get(path: str, query: tuple[tuple[str, str], ...] = ()) -> dict:
    """Requêtes ChEMBL avec diagnostic et courte reprise sur indisponibilité transitoire.

    Les échecs ne sont jamais cachés. Les chemins SMILES ne sont pas inclus dans
    les messages d'erreur, pour éviter d'exposer la structure de recherche.
    """
    endpoint = path.split('/', 1)[0]
    try:
        r = requests.get(BASE + '/' + path, params=dict(query),
                         headers={'Accept':'application/json',
                                  'User-Agent':'MetaSafeAcademicPrototype/1.1'},
                         timeout=(4, 12))
        if r.status_code in (429, 502, 503, 504):
            # Une seule reprise courte ; n'insiste pas sur un service saturé.
            time.sleep(1.2)
            r = requests.get(BASE + '/' + path, params=dict(query),
                             headers={'Accept':'application/json',
                                      'User-Agent':'MetaSafeAcademicPrototype/1.1'},
                             timeout=(4, 12))
        r.raise_for_status()
        value = r.json()
        if not isinstance(value, dict):
            raise SourceUnavailable(f'ChEMBL/{endpoint} : réponse JSON inattendue.')
        return value
    except requests.Timeout as exc:
        raise SourceUnavailable(f'ChEMBL/{endpoint} : délai dépassé.') from exc
    except requests.HTTPError as exc:
        code = exc.response.status_code if exc.response is not None else '?'
        raise SourceUnavailable(f'ChEMBL/{endpoint} : HTTP {code}.') from exc
    except (requests.RequestException, ValueError) as exc:
        raise SourceUnavailable(f'ChEMBL/{endpoint} : connexion ou JSON inexploitable ({type(exc).__name__}).') from exc


class Chembl:
    def get(self, path: str, **params: Any) -> dict:
        args = tuple(sorted((str(k), str(v)) for k, v in params.items() if v is not None))
        try:
            return _chembl_get(path, args)
        except SourceUnavailable as exc:
            # Une reprise pour les erreurs transitoires de l'API mécanismes.
            # Les recherches d'identité possèdent déjà plusieurs méthodes de secours.
            if (not path.startswith('mechanism.') or
                    not ('HTTP 500' in str(exc) or 'délai dépassé' in str(exc))):
                raise
            time.sleep(1)
            return _chembl_get(path, args)

    def exact(self, smiles: str, name: str = '') -> dict | None:
        """Identifier une structure sans dépendre d'un flexmatch lourd en premier.

        Une correspondance NOM seule ne suffit jamais : RDKit vérifie le SMILES.
        En cas de défaillance d'une méthode, on essaie les suivantes. Seule une
        panne de TOUTES les méthodes est renvoyée « source indisponible ».
        """
        errors = []
        at_least_one_response = False

        def validated(rows):
            candidates = [v for v in rows if isinstance(v, dict) and
                          _valid_id(v.get('molecule_chembl_id')) and
                          _same_structure(smiles, _mol_smiles(v))]
            return (sorted(candidates,
                           key=lambda x: (_phase(x.get('max_phase')), bool(x.get('pref_name'))),
                           reverse=True)[0] if candidates else None)

        # 1. Pour les DCI : recherche NOM avant le filtrage structural coûteux.
        # Le résultat n'est accepté qu'après comparaison des structures RDKit.
        if name and not name.startswith('SMILES') and len(name) < 90:
            try:
                result = self.get('molecule/search.json', q=name.strip(), limit=18)
                at_least_one_response = True
                hit = validated(result.get('molecules', []))
                if hit: return hit
            except SourceUnavailable as exc:
                errors.append(str(exc))

        # 2. Recherche par InChIKey calculé sur la structure saisie.
        # Ce point d'entrée accepte une molécule précise sans flexmatch.
        try:
            from rdkit.Chem import inchi
            key = inchi.MolToInchiKey(Chem.MolFromSmiles(smiles))
            if key:
                try:
                    hit = self.get('molecule/' + key + '.json')
                    at_least_one_response = True
                    if validated([hit]): return hit
                except SourceUnavailable as exc:
                    # Un 404 = structure non référencée sous cette clé ;
                    # il ne prouve pas une indisponibilité de ChEMBL.
                    if 'HTTP 404' in str(exc):
                        at_least_one_response = True
                    else:
                        errors.append(str(exc))
        except (ValueError, RuntimeError, ImportError, AttributeError):
            pass

        # 3. Requête structurelle exacte, moins large que flexmatch.
        try:
            result = self.get('molecule.json',
                              molecule_structures__canonical_smiles=smiles,limit=12)
            at_least_one_response = True
            hit = validated(result.get('molecules', []))
            if hit: return hit
        except SourceUnavailable as exc:
            errors.append(str(exc))

        # 4. Flexmatch en dernier recours (représentations SMILES alternatives).
        try:
            result = self.get('molecule.json',
                              molecule_structures__canonical_smiles__flexmatch=smiles,
                              limit=18)
            at_least_one_response = True
            hit = validated(result.get('molecules', []))
            if hit: return hit
        except SourceUnavailable as exc:
            errors.append(str(exc))

        if not at_least_one_response:
            raise SourceUnavailable('Identification ChEMBL indisponible après '
                                    'plusieurs méthodes : ' + '; '.join(errors[:3]))
        return None

    def similar(self, smiles: str, cutoff: int = SIMILARITY_MIN) -> list[dict]:
        # API officielle : /similarity/{SMILES}/{seuil}.json ; encoder #, /, +, etc.
        path = 'similarity/' + quote(smiles, safe='') + '/' + str(cutoff) + '.json'
        return self.get(path, limit=70).get('molecules', [])

    def mechanisms(self, molecule_id: str) -> list[dict]:
        if not _valid_id(molecule_id): return []
        return self.get('mechanism.json', molecule_chembl_id=molecule_id, limit=50).get('mechanisms', [])

    def molecule(self, molecule_id: str) -> dict:
        if not _valid_id(molecule_id): return {}
        return self.get('molecule/' + molecule_id + '.json')

    def target(self, target_id: str) -> dict:
        if not _valid_id(target_id): return {}
        return self.get('target/' + target_id + '.json')

    def search_target(self, label: str) -> list[dict]:
        if _valid_id(label):
            one = self.target(label)
            return [one] if one else []
        return self.get('target/search.json', q=label, limit=8).get('targets', [])

    def target_drugs(self, target_id: str, action: str = '') -> list[dict]:
        if not _valid_id(target_id): return []
        args = dict(target_chembl_id=target_id, limit=100)
        if action:
            args['action_type'] = action
        return self.get('mechanism.json', **args).get('mechanisms', [])

    def warnings(self, molecule_id: str) -> list[dict]:
        if not _valid_id(molecule_id): return []
        return self.get('drug_warning.json', molecule_chembl_id=molecule_id, limit=25).get('drug_warnings', [])

    def activities(self, molecule_id: str) -> list[dict]:
        if not _valid_id(molecule_id): return []
        # Ne pas confondre mesure biologique et mécanisme curaté.
        return self.get('activity.json', molecule_chembl_id=molecule_id, limit=100,
                        standard_type__in='Ki,Kd,IC50').get('activities', [])


def _mol_smiles(entry: dict) -> str:
    return (entry.get('molecule_structures') or {}).get('canonical_smiles') or ''


def _same_structure(a: str, b: str) -> bool:
    if not b: return False
    try:
        return canonical_smiles(a) == canonical_smiles(b)
    except ValueError:
        return False


def _to_mechanism(row: dict, targets: dict[str, str]) -> dict:
    tid = row.get('target_chembl_id') or ''
    return {'cible_id': tid if _valid_id(tid) else None,
            'cible': targets.get(tid) or None,
            'action': row.get('action_type') or None,
            'mecanisme': row.get('mechanism_of_action') or None,
            'origine': 'ChEMBL · annotation mécanistique curatée',
            'references': [x.get('ref_url') for x in (row.get('mechanism_refs') or [])[:4]
                           if isinstance(x, dict) and str(x.get('ref_url','')).startswith('https://')]}


def _target_names(client: Chembl, rows: list[dict]) -> dict[str, str]:
    ids = list(dict.fromkeys(x.get('target_chembl_id') for x in rows if _valid_id(x.get('target_chembl_id'))))[:4]
    out = {}
    for tid in ids:
        try:
            data = client.target(tid)
            out[tid] = data.get('pref_name') or tid
        except SourceUnavailable:
            out[tid] = tid
    return out


def _warning_items(rows: list[dict], cid: str) -> list[dict]:
    items = []
    for row in rows[:8]:
        if not isinstance(row, dict): continue
        items.append({'type': str(row.get('warning_type') or 'Signal documenté')[:80],
                      'classe': str(row.get('warning_class') or '')[:120],
                      'description': str(row.get('warning_description') or '')[:400],
                      'pays': str(row.get('warning_country') or '')[:100],
                      'annee': row.get('warning_year'),
                      'source': f'https://www.ebi.ac.uk/chembl/explore/compound/{cid}'})
    return items


def _ddinter_indications(drug: str) -> dict:
    """Nombre de paires positives dans la base locale : pas une mesure d'innocuité.

    Aucune ligne ne signifie couverture inconnue, pas zéro interaction.
    """
    if not drug or len(drug)>100:
        return {'etat':'non_disponible', 'message':'Nom du médicament inconnu'}
    path = Path(__file__).resolve().parent/'data'/'ddinter'/'ddinter.sqlite'
    if not path.exists():
        return {'etat':'non_disponible', 'message':'Base DDInter locale non installée'}
    try:
        con = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=2)
        try:
            rows = con.execute('''SELECT level, drug_a, drug_b FROM ddinter_pairs
                                  WHERE drug_a=? COLLATE NOCASE OR drug_b=? COLLATE NOCASE
                                  LIMIT 2500''', (drug, drug)).fetchall()
        finally:
            con.close()
    except (sqlite3.Error, OSError):
        return {'etat':'non_disponible', 'message':'Base DDInter illisible'}
    if not rows:
        return {'etat':'non_documente', 'message':'Aucune paire indexée sous ce nom : couverture non établie'}
    counts = {'Major':0, 'Moderate':0, 'Minor':0}
    partners = []
    for level, a, b in rows:
        if level in counts: counts[level] += 1
        if len(partners)<6:
            partners.append({'medicament':b if a.casefold()==drug.casefold() else a, 'niveau':level})
    return {'etat':'paires_documentees','total_paires_indexees':len(rows), 'niveaux':counts,
            'exemples':partners, 'source':'DDInter local · classification propre à la base',
            'note':'Ce sont des paires recensées, non un nombre attendu d’interactions par patient.'}


def _act_report(rows: list[dict], primary_target: str | None) -> dict:
    """Présenter mesures on/off sans comparer des IC50 d'essais hétérogènes.

    Une simple liste de valeurs de différents essais ne valide aucune sélectivité.
    """
    on, off = [], []
    for r in rows:
        if r.get('standard_relation') != '=' or r.get('standard_units') != 'nM':
            continue
        if r.get('standard_type') not in ('Ki', 'Kd', 'IC50'):
            continue
        if r.get('target_organism') != 'Homo sapiens':
            continue
        try:
            val = float(r.get('standard_value'))
            if not math.isfinite(val) or val <= 0: continue
        except (TypeError, ValueError):
            continue
        o={'cible_id':r.get('target_chembl_id'), 'type':r.get('standard_type'),
           'valeur_nm':round(val,3), 'essai':r.get('assay_chembl_id')}
        if primary_target and r.get('target_chembl_id') == primary_target:
            if len(on)<5: on.append(o)
        elif r.get('target_chembl_id') and len(off)<12:
            off.append(o)
    return {'sur_cible':on, 'autres_cibles':off,
            'interpretation':'Mesures issues d’essais potentiellement différents : pas de ratio de sélectivité calculé automatiquement.'}


def _enrich_drug(client: Chembl, molecule: dict, *, get_activity=False) -> dict:
    cid = molecule.get('molecule_chembl_id')
    info = {'id':cid, 'nom':molecule.get('pref_name') or cid, 'max_phase':molecule.get('max_phase'),
            'premiere_autorisation':molecule.get('first_approval'),
            'statut':'max_phase 4 dans ChEMBL ≠ commercialisation actuelle vérifiée',
            'smiles':_mol_smiles(molecule),
            'url':f'https://www.ebi.ac.uk/chembl/explore/compound/{cid}' if _valid_id(cid) else None,
            'interactions': _ddinter_indications(molecule.get('pref_name') or '')}
    try:
        info['alertes'] = _warning_items(client.warnings(cid), cid)
        info['etat_alertes'] = 'signaux_documentes' if info['alertes'] else 'absence_de_signal_dans_cette_requete_ne_signifie_pas_absence_de_risque'
    except SourceUnavailable as exc:
        info['alertes'] = []
        info['etat_alertes'] = 'source_indisponible : ' + str(exc)
    if get_activity:
        try:
            info['bioactivites'] = client.activities(cid)
        except SourceUnavailable:
            info['bioactivites'] = []
    return info


def _scoring(*, comparison: list[dict], scenario: str) -> dict:
    """État du score : aucune absence de signal n'est notée comme « sûre ».

    Une vraie échelle 0–100 nécessiterait dataset d'entraînement/validation, doses,
    comparabilité, mécanismes et résultats négatifs attestés. Les seuls enregistrements
    ChEMBL/DDInter sont des signalements positifs : pas de dénominateur pour la sécurité.
    """
    has_tox = any(x.get('alertes') for x in comparison)
    has_ddi = any(x.get('interactions',{}).get('etat') == 'paires_documentees' for x in comparison)
    has_act = any(bool(x.get('selectivite',{}).get('sur_cible')) and bool(x.get('selectivite',{}).get('autres_cibles')) for x in comparison)
    return {'valeur':None, 'sur':100, 'statut':'non_calibré',
            'dimensions':{'toxicite':{'signaux_positifs':has_tox,'poids_propose':40},
                          'interactions':{'signaux_positifs':has_ddi,'poids_propose':25},
                          'selectivite':{'mesures_on_et_off':has_act,'poids_propose':35}},
            'message':('Les sources fournissent des signaux et des mesures, mais pas de preuves '
                       'd’absence de risque ni de validation d’un score sur 100. Aucun chiffre inventé.'),
            'projet':'Pondérations 40/25/35 à valider sur un jeu de médicaments de référence.',
            'extrapolation': scenario == 'B'}


def _molecule_record(entry: dict, simil: float | None, method: str) -> dict:
    cid = entry.get('molecule_chembl_id')
    return {'id':cid, 'nom':entry.get('pref_name') or cid,
            'smiles':_mol_smiles(entry), 'similarite_pct':simil,
            'methode_similarite':method,
            'max_phase':entry.get('max_phase'),
            'url':f'https://www.ebi.ac.uk/chembl/explore/compound/{cid}' if _valid_id(cid) else None}


def _resolve_target(client: Chembl, raw: str) -> tuple[dict | None, list[dict]]:
    if not raw:
        return None, []
    candidates = client.search_target(raw)
    result=[]
    for r in candidates[:5]:
        tid = r.get('target_chembl_id')
        if not _valid_id(tid): continue
        exact = tid.casefold() == raw.casefold() or _name(r.get('pref_name'))==_name(raw)
        result.append({'id':tid, 'nom':r.get('pref_name') or tid,
                       'organisme':r.get('organism'), 'exact':exact,
                       'url':f'https://www.ebi.ac.uk/chembl/explore/target/{tid}'})
    # Par défaut, exiger une correspondance exacte. Montrer les candidats sinon.
    exact = next((x for x in result if x['exact']), None)
    return exact, result


def _target_comparators(client: Chembl, mechanism_rows: list[dict], input_cid: str | None) -> list[dict]:
    chosen=[]
    seen=set([input_cid] if input_cid else [])
    for mechanism in mechanism_rows[:2]:
        tid=mechanism.get('target_chembl_id')
        action=mechanism.get('action_type') or ''
        try:
            entries=client.target_drugs(tid,action)
        except SourceUnavailable:
            continue
        entries=sorted(entries,key=lambda x:_phase(x.get('max_phase')),reverse=True)
        for entry in entries:
            cid=entry.get('molecule_chembl_id')
            if not _valid_id(cid) or cid in seen: continue
            seen.add(cid)
            chosen.append({'id':cid, 'cible_id':tid,
                           'action':entry.get('action_type'), 'mecanisme':entry.get('mechanism_of_action')})
            if len(chosen) >= MAX_COMPARATORS: break
        if len(chosen) >= MAX_COMPARATORS: break
    if not chosen:return []

    def worker(row):
        try:
            mol = client.molecule(row['id'])
            if not mol:return None
            enriched=_enrich_drug(client,mol)
            enriched.update({'cible_id':row['cible_id'], 'action':row['action'], 'mecanisme':row['mecanisme']})
            return enriched
        except SourceUnavailable:
            return {'id':row['id'], 'nom':row['id'], 'cible_id':row['cible_id'],
                    'action':row['action'], 'mecanisme':row['mecanisme'],
                    'alertes':[], 'interactions':{'etat':'source_indisponible'},
                    'url':f'https://www.ebi.ac.uk/chembl/explore/compound/{row["id"]}'}
    with ThreadPoolExecutor(max_workers=5) as pool:
        return [x for x in pool.map(worker,chosen) if x]


def analyze(body: SafetyInput, client: Chembl | None = None) -> dict:
    client = client or Chembl()
    sm = canonical_smiles(body.smiles)
    out = {'seuil_analogie_pct':SIMILARITY_MIN, 'structure_analysee':sm,
           'saisie_nom':body.name, 'scenario':None, 'molécule_exacte':None,
           'mécanismes':[], 'analogues':[], 'analogue_reference':None,
           'comparateurs':[], 'cible_renseignee':body.target or None,
           'candidats_cible':[], 'mises_en_garde':[], 'sources':[{'nom':'ChEMBL','url':'https://www.ebi.ac.uk/chembl/'}],
           'recommandation':'Résultats de recherche : ne pas utiliser pour une décision clinique.'}
    try:
        exact = client.exact(sm, body.name)
    except SourceUnavailable as exc:
        return {**out, 'scenario':'indisponible', 'erreur':str(exc),
                'score':_scoring(comparison=[],scenario='indisponible')}

    exact_moa=[]
    mechanism_unavailable=False
    if exact and _valid_id(exact.get('molecule_chembl_id')):
        out['molécule_exacte'] = _molecule_record(exact, 100.0, 'Identité canonique RDKit stéréochimie conservée')
        try:
            exact_moa = client.mechanisms(exact['molecule_chembl_id'])
        except SourceUnavailable as exc:
            mechanism_unavailable=True
            out['mises_en_garde'].append('Mécanisme exact indisponible : '+str(exc))

    # Une panne ChEMBL n'est pas une preuve d'absence de mécanisme documenté.
    # Ne pas reclasser une structure exacte connue en scénario B ou C.
    if exact and mechanism_unavailable:
        out['scenario']='partiel'
        out['niveau_preuve']='Structure exacte reconnue ; mécanisme temporairement inaccessible.'
        out['molecule_etudiee']=_enrich_drug(client, exact)
        out['score']=_scoring(comparison=[out['molecule_etudiee']], scenario='partiel')
        return out

    # A : une structure EXACTE dans ChEMBL avec mécanisme curaté.
    # Pas de déclaration automatique « commercialisé actuellement ».
    if exact and exact_moa:
        out['scenario']='A'
        out['niveau_preuve']='Mécanisme direct documenté pour la structure exacte ChEMBL.'
        names=_target_names(client,exact_moa)
        out['mécanismes']=[_to_mechanism(x,names) for x in exact_moa[:5]]
        out['commercialisation']='Statut de mise sur le marché non établi par ChEMBL seul ; vérifier BDPM/RCP.'
        mol=_enrich_drug(client,exact,get_activity=True)
        main_tid=next((m.get('target_chembl_id') for m in exact_moa if _valid_id(m.get('target_chembl_id'))),None)
        mol['selectivite']=_act_report(mol.pop('bioactivites',[]),main_tid)
        out['molecule_etudiee']=mol
        out['comparateurs']=_target_comparators(client,exact_moa,exact['molecule_chembl_id'])
    else:
        # B : aucune annotation mécanistique directe ; recherche d'analogues ChEMBL >=70%.
        try:
            raw=client.similar(sm, SIMILARITY_MIN)
        except SourceUnavailable as exc:
            if not body.target:
                # Si une structure exacte a déjà été reconnue, garder sa fiche
                # même si l'annotation mécanistique / analogie est indisponible.
                if exact:
                    out['scenario'] = 'partiel'
                    out['niveau_preuve'] = 'Structure exacte reconnue dans ChEMBL ; mécanisme non récupéré.'
                    out['erreur'] = str(exc)
                    out['molecule_etudiee'] = _enrich_drug(client, exact)
                    out['score'] = _scoring(comparison=[out['molecule_etudiee']],scenario='partiel')
                    return out
                return {**out, 'scenario':'indisponible', 'erreur':str(exc),
                        'score':_scoring(comparison=[],scenario='indisponible')}
            raw=[]
            out['mises_en_garde'].append('Recherche structurale inaccessible : '+str(exc))
        checked=[]
        used=set()
        for entry in raw:
            if not isinstance(entry,dict):continue
            cid=entry.get('molecule_chembl_id')
            if not _valid_id(cid) or cid in used:continue
            used.add(cid)
            a_sm = _mol_smiles(entry)
            if not a_sm or _same_structure(sm,a_sm):continue
            similarity=_pct(entry.get('similarity'))
            method='Score de similarité fourni par ChEMBL'
            if similarity is None:
                similarity=_rdkit_similarity(sm,a_sm)
                method='Tanimoto RDKit, Morgan radius 2, 2048 bits'
            if similarity is None or similarity < SIMILARITY_MIN:continue
            checked.append((entry,similarity,method))
        checked.sort(key=lambda x:x[1],reverse=True)
        annotated=[]
        ranked=checked[:MAX_ANALOGS]
        def read_moa(item):
            entry,sim,method=item
            analog=_molecule_record(entry,round(sim,1),method)
            try: moa=client.mechanisms(analog['id'])
            except SourceUnavailable: moa=[]
            analog['mecanismes_documentes']=len(moa)
            return entry,analog,moa
        # Plusieurs requêtes ChEMBL indépendantes : ne pas bloquer 10x sur un seul job.
        with ThreadPoolExecutor(max_workers=5) as pool:
            results=list(pool.map(read_moa,ranked))
        for entry,analog,moa in results:
            out['analogues'].append(analog)
            if moa: annotated.append((entry,analog,moa))
        if annotated:
            # Éviter « l'analogue le plus proche » sans mécanisme documenté.
            ref, refinfo, moa = annotated[0]
            out['scenario']='B'
            out['niveau_preuve']='Hypothèse extrapolée à partir d’un analogue distinct ; cible et sécurité non confirmées pour la structure soumise.'
            out['analogue_reference']=refinfo
            out['mécanismes']=[_to_mechanism(x,_target_names(client,moa)) for x in moa[:5]]
            ref_d=_enrich_drug(client,ref,get_activity=True)
            tid=next((m.get('target_chembl_id') for m in moa if _valid_id(m.get('target_chembl_id'))),None)
            ref_d['selectivite']=_act_report(ref_d.pop('bioactivites',[]),tid)
            out['donnees_analogue_reference']=ref_d
            out['comparateurs']=_target_comparators(client,moa,refinfo['id'])
            out['mises_en_garde'].append('≥70 % de similarité structurale ne démontre ni même cible, ni même efficacité, ni même toxicité.')
        else:
            # C : cible utilisateur facultative ; ne pas prétendre que la molécule la module.
            out['scenario']='C'
            out['niveau_preuve']='Aucun analogue ≥70 % avec mécanisme curaté n’a été identifié dans les résultats interrogés.'
            out['mises_en_garde'].append('Absence d’analogue identifié ≠ absence d’analogue dans toutes les bases.')
            if body.target:
                try:
                    target, candidates=_resolve_target(client,body.target)
                    out['candidats_cible']=candidates
                    if target:
                        out['mécanismes']=[{'cible_id':target['id'], 'cible':target['nom'],
                                            'action':body.action or None,
                                            'mecanisme':'Cible déclarée par l’utilisateur, NON établie expérimentalement',
                                            'origine':'Saisie utilisateur', 'references':[]}]
                        out['comparateurs']=_target_comparators(client,[{'target_chembl_id':target['id'],
                                            'action_type':body.action or ''}],None)
                    else:
                        out['mises_en_garde'].append('Cible non identifiée de façon exacte dans ChEMBL ; préciser un identifiant CHEMBL de cible.')
                except SourceUnavailable as exc:
                    out['mises_en_garde'].append('Recherche de la cible indisponible : '+str(exc))

    out['score']=_scoring(comparison=([out.get('molecule_etudiee')] if out.get('molecule_etudiee') else [])+
                          ([out.get('donnees_analogue_reference')] if out.get('donnees_analogue_reference') else [])+
                          out['comparateurs'],scenario=out['scenario'])
    return out


@router.post('/analyze')
def analyze_api(body: SafetyInput):
    try:
        result = analyze(body)
        from pharma_safety_score_enrich import remember
        remember(body.smiles, body.name, result)
        return result
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception:
        # Ne jamais exposer les secrets/tracebacks ni transformer une panne en « sûr ».
        raise HTTPException(status_code=503, detail='Analyse comparative temporairement indisponible ; résultats non interprétables.')


@router.get('/status')
def status():
    return {'actif':True,'seuil_analogie_pct':SIMILARITY_MIN,
            'base':'ChEMBL API officielle', 'ddinter_local':(Path(__file__).resolve().parent/'data/ddinter/ddinter.sqlite').exists(),
            'score':'barème clinique V2 activé — indice académique non validé',
            'note':'Ne pas saisir de molécule confidentielle sans autorisation : SMILES transmis à ChEMBL.'}


# --- METASAFE SCORE CLINIQUE V3 : ADDON ---
from pharma_safety_score_bridge import attach as _meta_attach_score, summarize_auto as _meta_summarize_auto
_meta_attach_score(router, _ddinter_indications)

def _scoring(*, comparison: list[dict], scenario: str) -> dict:
    # Remplace le stub `non_calibré` par le moteur réel à couverture explicite.
    return _meta_summarize_auto(comparison, scenario)


# --- METASAFE RCP AUTOMATIQUE V1 ---
from pharma_safety_auto_rcp import attach as _attach_auto_rcp
_attach_auto_rcp(router, _ddinter_indications)

# MetaSafe v4 liaison du contexte ChEMBL/ADMET au score clinique
