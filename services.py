"""Connecteurs vers des API publiques et calculs structuraux locaux.
Aucune donnée n'est générée lorsque la source n'a pas répondu.
"""
from __future__ import annotations
import logging
import os
import re
import threading
from datetime import datetime, timezone
from urllib.parse import quote
from typing import Any
from name_resolution import search_variants

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

LOG = logging.getLogger(__name__)
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "MoleculeEvidenceWorkbench/1.1 (research; contact: local-application)", "Accept": "application/json"})
SESSION.mount("https://", HTTPAdapter(max_retries=Retry(total=2, backoff_factor=.4, status_forcelist=[429, 500, 502, 503, 504])))
TIMEOUT = (4, 14)

class SourceError(Exception):
    pass

def fetch(url: str, params: dict | None = None) -> dict:
    try:
        r = SESSION.get(url, params=params, timeout=TIMEOUT)
        if r.status_code == 404:
            raise SourceError("Aucun résultat (HTTP 404)")
        r.raise_for_status()
        return r.json()
    except (requests.RequestException, ValueError) as exc:
        raise SourceError(str(exc)[:180]) from exc

def status(name: str, state: str, detail: str, url: str | None = None, kind: str = "source") -> dict:
    return {"name": name, "state": state, "detail": detail, "url": url, "kind": kind}

PROPERTIES = "MolecularFormula,MolecularWeight,XLogP,TPSA,HBondDonorCount,HBondAcceptorCount,RotatableBondCount,SMILES,ConnectivitySMILES,InChIKey,IUPACName,ExactMass"
PUBCHEM_ROOT = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound"

def resolve_pubchem(query: str, mode: str = "name") -> dict:
    """Résolution nom -> CID -> SMILES stéréochimique. Ne jamais deviner un SMILES."""
    if mode == "smiles":
        # SMILES complexe via POST pour ne pas casser la syntaxe des URLs.
        try:
            r = SESSION.post(f"{PUBCHEM_ROOT}/smiles/cids/JSON", data={"smiles": query}, timeout=TIMEOUT)
            r.raise_for_status()
            ids = (r.json().get("IdentifierList") or {}).get("CID") or []
        except (requests.RequestException, ValueError) as exc:
            raise SourceError("Impossible de résoudre ce SMILES dans PubChem : " + str(exc)[:140]) from exc
    elif re.fullmatch(r"CID:\s*\d{1,12}", query, flags=re.I):
        ids = [int(query.split(":", 1)[1].strip())]
    else:
        ids = []
        last_error = None
        matched_name = query
        for variant in search_variants(query):
            try:
                result = fetch(f"{PUBCHEM_ROOT}/name/{quote(variant, safe='')}/cids/JSON")
                ids = (result.get("IdentifierList") or {}).get("CID") or []
                if ids:
                    matched_name = variant
                    break
            except SourceError as exc:
                last_error = exc
        if not ids and last_error:
            raise SourceError(f"Aucune correspondance PubChem pour les graphies testées : {last_error}")
    if not ids:
        raise SourceError("Aucun identifiant PubChem trouvé")
    cid = ids[0]
    j = fetch(f"{PUBCHEM_ROOT}/cid/{cid}/property/{PROPERTIES}/JSON")
    props = (j.get("PropertyTable") or {}).get("Properties") or []
    if not props:
        raise SourceError("PubChem n'a fourni aucune propriété structurale")
    pc = props[0]
    smiles = pc.get("SMILES") or pc.get("CanonicalSMILES") or pc.get("ConnectivitySMILES")
    if not smiles:
        raise SourceError("Molécule trouvée, mais pas de SMILES utilisable")
    return {"cid": cid, "smiles": smiles, "properties": pc,
            "other_cids": ids[1:6], "ambiguous": len(ids) > 1,
            "matched_name": locals().get("matched_name", query),
            "url": f"https://pubchem.ncbi.nlm.nih.gov/compound/{cid}"}

def rdkit_descriptors(smiles: str) -> dict:
    try:
        from rdkit import Chem
        from rdkit.Chem import Descriptors, Lipinski, rdMolDescriptors
    except ImportError as exc:
        raise SourceError("RDKit absent ; installer les dépendances") from exc
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise SourceError("SMILES non reconnu par RDKit")
    return {
        "Masse moléculaire (RDKit)": {"value": round(Descriptors.MolWt(mol), 3), "unit": "g/mol"},
        "cLogP (Crippen, RDKit)": {"value": round(Descriptors.MolLogP(mol), 3), "unit": ""},
        "TPSA (RDKit)": {"value": round(rdMolDescriptors.CalcTPSA(mol), 3), "unit": "Å²"},
        "Donneurs de liaison H": {"value": Lipinski.NumHDonors(mol), "unit": ""},
        "Accepteurs de liaison H": {"value": Lipinski.NumHAcceptors(mol), "unit": ""},
        "Liaisons rotatives": {"value": Lipinski.NumRotatableBonds(mol), "unit": ""},
        "Lipinski : violations (RDKit)": {"value": sum([Descriptors.MolWt(mol) > 500, Descriptors.MolLogP(mol) > 5, Lipinski.NumHDonors(mol) > 5, Lipinski.NumHAcceptors(mol) > 10]), "unit": ""},
        "Fraction sp³": {"value": round(rdMolDescriptors.CalcFractionCSP3(mol), 3), "unit": ""},
        "Cycles aromatiques": {"value": rdMolDescriptors.CalcNumAromaticRings(mol), "unit": ""},
    }

_MODEL = None
_MODEL_LOCK = threading.Lock()

def admet_predict(smiles: str) -> dict:
    """Vraie inférence locale ADMET-AI, uniquement quand USE_ADMET_AI=1."""
    if os.getenv("USE_ADMET_AI", "0") != "1":
        raise SourceError("Non activé : configurer USE_ADMET_AI=1 puis installer admet-ai")
    global _MODEL
    try:
        with _MODEL_LOCK:
            if _MODEL is None:
                from admet_ai import ADMETModel
                _MODEL = ADMETModel()
            result = _MODEL.predict(smiles=smiles)
        if not isinstance(result, dict):
            raise SourceError("Format de réponse ADMET-AI inattendu")
        output = {}
        for key, val in result.items():
            try:
                number = float(val)
                if number == number and abs(number) != float("inf"):
                    output[str(key)] = round(number, 5)
            except (ValueError, TypeError):
                pass
        if not output:
            raise SourceError("Aucune valeur ADMET-AI exploitable")
        return output
    except ImportError as exc:
        raise SourceError("Module admet-ai non installé ; voir INSTALLATION.md") from exc
    except SourceError:
        raise
    except Exception as exc:
        LOG.exception("ADMET-AI a échoué")
        raise SourceError(f"Échec réel du calcul ADMET-AI ({type(exc).__name__})") from exc

def _text(value: Any, limit: int = 1250) -> str:
    if isinstance(value, list):
        value = " ".join(str(x) for x in value)
    return str(value or "").strip()[:limit]

def fda_label(name: str) -> dict:
    # Le filtrage est sur le nom exact FDA, sans prétendre que la notice est exhaustive.
    term = f'openfda.generic_name:"{name}" OR openfda.brand_name:"{name}"'
    url = "https://api.fda.gov/drug/label.json"
    j = fetch(url, {"search": term, "limit": 3})
    records = j.get("results") or []
    if not records:
        raise SourceError("Aucune notice dans openFDA")
    matched = records[0]
    label = {key: _text(matched.get(key)) for key in (
        "boxed_warning", "indications_and_usage", "contraindications", "warnings_and_cautions",
        "pregnancy", "lactation", "nursing_mothers", "pediatric_use", "geriatric_use",
        "renal_impairment", "hepatic_impairment", "use_in_specific_populations",
        "clinical_pharmacology", "pharmacokinetics", "adverse_reactions", "drug_interactions")}
    label["set_id"] = matched.get("set_id")
    return {"label": label, "url": "https://open.fda.gov/apis/drug/label/"}

def fda_events(name: str) -> dict:
    url = "https://api.fda.gov/drug/event.json"
    j = fetch(url, {"search": f'patient.drug.openfda.generic_name:"{name}"',
                    "count": "patient.reaction.reactionmeddrapt.exact", "limit": 10})
    return {"results": [{"term": x.get("term"), "reports": x.get("count")} for x in j.get("results", [])],
            "url": "https://open.fda.gov/apis/drug/event/"}

def fda_recalls(name: str) -> dict:
    url = "https://api.fda.gov/drug/enforcement.json"
    j = fetch(url, {"search": f'openfda.generic_name:"{name}" OR openfda.brand_name:"{name}"', "limit": 5})
    return {"results": [{"date": x.get("report_date"), "reason": _text(x.get("reason_for_recall"), 480),
                         "status": x.get("status"), "recall_number": x.get("recall_number")}
                        for x in j.get("results", [])],
            "url": "https://open.fda.gov/apis/drug/enforcement/"}

def clinical_trials(name: str) -> dict:
    url = "https://clinicaltrials.gov/api/v2/studies"
    j = fetch(url, {"query.intr": name, "pageSize": 12, "sort": "LastUpdatePostDate:desc", "format": "json"})
    out = []
    for study in j.get("studies", []):
        p = study.get("protocolSection") or {}
        ident = p.get("identificationModule") or {}
        nct = ident.get("nctId")
        if not nct:
            continue
        out.append({"id": nct, "title": ident.get("briefTitle"), "state": (p.get("statusModule") or {}).get("overallStatus"),
                    "phase": (p.get("designModule") or {}).get("phases"), "url": f"https://clinicaltrials.gov/study/{nct}"})
    return {"results": out, "url": "https://clinicaltrials.gov/"}

def chembl(name: str) -> dict:
    url = "https://www.ebi.ac.uk/chembl/api/data/molecule/search.json"
    j = fetch(url, {"q": name, "limit": 15})
    mols = j.get("molecules") or []
    # Le moteur ChEMBL est approximatif. Ne jamais choisir arbitrairement le premier résultat.
    exact = [m for m in mols if (m.get("pref_name") or "").casefold() == name.casefold()]
    if not exact:
        raise SourceError("ChEMBL : aucune correspondance de nom exact ; association non déduite")
    mol = exact[0]
    cid = mol["molecule_chembl_id"]
    j2 = fetch("https://www.ebi.ac.uk/chembl/api/data/mechanism.json", {"molecule_chembl_id": cid, "limit": 25})
    return {"id": cid, "phase": mol.get("max_phase"),
            "mechanisms": [x.get("mechanism_of_action") for x in j2.get("mechanisms", []) if x.get("mechanism_of_action")],
            "url": f"https://www.ebi.ac.uk/chembl/compound_report_card/{cid}/"}

def pubmed(name: str) -> dict:
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
    j = fetch(base + "esearch.fcgi", {"db": "pubmed", "term": f'"{name}"[Title/Abstract] AND (pharmacokinetics OR toxicity OR safety)',
                                        "retmode": "json", "retmax": 8, "sort": "pub date"})
    ids = (j.get("esearchresult") or {}).get("idlist") or []
    if not ids:
        return {"results": [], "url": "https://pubmed.ncbi.nlm.nih.gov/"}
    details = fetch(base + "esummary.fcgi", {"db": "pubmed", "id": ",".join(ids), "retmode": "json"})
    res = details.get("result") or {}
    out = []
    for pmid in ids:
        a = res.get(str(pmid)) or {}
        out.append({"id": pmid, "title": a.get("title"), "date": a.get("pubdate"),
                    "journal": a.get("fulljournalname"), "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"})
    return {"results": out, "url": "https://pubmed.ncbi.nlm.nih.gov/"}

CONNECTORS = {"FDA · notices": fda_label, "FDA · signalements": fda_events,
              "FDA · rappels": fda_recalls, "ClinicalTrials.gov": clinical_trials,
              "ChEMBL": chembl, "PubMed": pubmed}
NOT_CONNECTED = {
    "ANSM": "Pas de connecteur officiel configuré ; consulter directement les alertes ANSM.",
    "EMA": "Pas de connecteur officiel configuré ; consulter les décisions et documents EMA.",
    "SwissADME": "Pas de calcul SwissADME : aucun accès automatisé vérifié/configuré.",
    "ADMETlab 3.0": "API officielle expérimentale : service signalé instable.",
    "Deep-PK": "API disponible, activation optionnelle.",
    "ProTox 3.0": "API officielle documentée (limite 250/j/IP), mais protocole et service non vérifiés dans cette version.",
    "GLORYx": "Code public ; modèles FAME 3 à obtenir séparément et connecteur local non installé.",
}
DOC_LINKS = {"ANSM":"https://ansm.sante.fr/", "EMA":"https://www.ema.europa.eu/",
    "SwissADME":"https://www.swissadme.ch/", "ADMETlab 3.0":"https://admetlab3.scbdd.com/",
    "ProTox 3.0":"https://tox.charite.de/protox3/?site=faq",
    "GLORYx":"https://nerdd.zbh.uni-hamburg.de/gloryx/"}

def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def chembl_resolve(name: str) -> dict:
    exact = []
    matched = name
    for candidate in search_variants(name):
        j = fetch("https://www.ebi.ac.uk/chembl/api/data/molecule/search.json", {"q": candidate, "limit": 25})
        exact = [m for m in (j.get("molecules") or []) if (m.get("pref_name") or "").casefold() == candidate.casefold()]
        if exact:
            matched = candidate
            break
    for mol in exact:
        smiles = (mol.get("molecule_structures") or {}).get("canonical_smiles")
        if smiles:
            return {"cid": None, "smiles": smiles, "properties": {}, "other_cids": [], "ambiguous": len(exact) > 1,
                    "url": f'https://www.ebi.ac.uk/chembl/compound_report_card/{mol["molecule_chembl_id"]}/',
                    "origin": "ChEMBL", "matched_name": matched}
    raise SourceError("ChEMBL : aucune structure associée à ce nom exact")

# --- Extensions optionnelles : aucune simulation de modèle externe ---
def structure_image(smiles: str) -> str | None:
    """Produit une structure 2D locale avec RDKit, sans service tiers."""
    import base64
    try:
        from rdkit import Chem
        from rdkit.Chem.Draw import rdMolDraw2D
        molecule = Chem.MolFromSmiles(smiles)
        if molecule is None:
            return None
        drawer = rdMolDraw2D.MolDraw2DSVG(520, 350)
        options = drawer.drawOptions()
        options.addStereoAnnotation = True
        rdMolDraw2D.PrepareAndDrawMolecule(drawer, molecule)
        drawer.FinishDrawing()
        svg = drawer.GetDrawingText()
        return 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode('utf-8')).decode('ascii')
    except Exception:
        LOG.exception('Échec de la représentation 2D RDKit')
        return None


NOT_CONNECTED['ARS'] = 'Les ARS ne fournissent pas ici de flux exhaustif d’alertes par molécule ; rôle différent de l’ANSM.'
DOC_LINKS['ARS'] = 'https://www.ars.sante.fr/'
