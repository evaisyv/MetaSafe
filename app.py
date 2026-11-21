"""VIDAL intelligent × MetaSafe: traceable exploratory ADMET/metabolism prototype.

Start: uvicorn app:app --reload
This application does NOT validate clinical drug safety.
"""
from __future__ import annotations
import concurrent.futures as cf
import io, json, os, time, threading
from pathlib import Path
from urllib.parse import quote

import requests
from fastapi import FastAPI, Query, HTTPException, UploadFile, File
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from dotenv import load_dotenv

from chemistry import generate, profile, molecule, canonical, png_bytes, atom_sites
from alerts import detect
from identity import identify
from learning_metabolites import load_model, predict, train_csv
from similarity import analogs
from cyp import summarize as cyp_summary, interactions as cyp_interactions, REFERENCE as CYP_REFERENCES
from ocsr import recognize as ocsr_recognize, status as ocsr_status
from ocr_jobs import start as start_ocr_job, read as read_ocr_job
from evidence import dailymed, europe_pmc, source_texts, patient_profiles, pk_evidence, extract_recovery, recovered_mass, PARENT_ALIASES, trial_metabolic_outcomes, quantitative_clues
from scoring import score_detail
from chemistry_standardization import tautomer_identity
from ddi_evidence import known_interaction, prominent_for

load_dotenv()
APP_DIR=Path(__file__).resolve().parent
MODEL_PATH=APP_DIR/'models'/'metabolite_detection.joblib'
ONLINE=os.getenv('ALLOW_PUBCHEM','1')=='1'
ENABLE_TRAINING=os.getenv('ENABLE_TRAINING','0')=='1'
USE_ADMET=os.getenv('USE_ADMET_AI','1')=='1'
TTL=6*3600
from cache_borne import CacheBorne
CACHE=CacheBorne(max_entries=96, ttl_seconds=6*3600)
app=FastAPI(title='MetaSafe × VIDAL — V7.0 correctifs scientifiques',version='7.0.0')


def get(url, t=6):
    try:
        r=requests.get(url, timeout=t, headers={'Accept':'application/json','User-Agent':'MetaSafe-ResearchPrototype/3.0'})
        return r.json() if r.ok else None
    except (requests.RequestException, ValueError):return None


def cut(v,n=1300):
    if isinstance(v,list): v=' '.join(str(x) for x in v)
    return str(v)[:n] if v else None


def openfda(name):
    from us_label_matching import same_single_us_active
    q=quote(f'openfda.generic_name:"{name}"',safe='')
    labels=get(f'https://api.fda.gov/drug/label.json?search={q}&limit=6')
    found=(labels or {}).get('results') or []
    exact=[]
    for record in found:
        generic=[str(x).lower() for x in record.get('openfda',{}).get('generic_name',[]) if x]
        # Reject obviously mixed medicines: aliases in combined product labels are possible.
        has_exact=any(same_single_us_active(g,name) for g in generic)
        if has_exact:exact.append(record)
    l=(exact or [{}])[0]  # refuse les faux appariements d'étiquetage
    fda_fields=('boxed_warning','contraindications','pregnancy','lactation','nursing_mothers',
        'pediatric_use','geriatric_use','use_in_specific_populations','renal_impairment',
        'hepatic_impairment','pharmacokinetics','clinical_pharmacology','metabolism',
        'excretion','drug_interactions','warnings_and_cautions','active_ingredient')
    fields={k:cut(l.get(k),6000 if k in ('pharmacokinetics','clinical_pharmacology','metabolism','excretion') else 1600) for k in fda_fields}
    fields['nursing']=fields['nursing_mothers']
    fields['hepatic_renal']=fields['use_in_specific_populations']
    return {'label': fields if l else None,
            'retrieved': bool(l),
            'identity_confidence':'nom générique égal' if exact else 'recherche approximative, correspondance à contrôler',
            'url':(f'https://api.fda.gov/drug/label.json?search=set_id%3A%22{quote(str(l.get("set_id")),safe="")}%22&limit=1'
                   if l and l.get('set_id') else 'https://open.fda.gov/apis/drug/label/')}


def chembl(name):
    j=get(f'https://www.ebi.ac.uk/chembl/api/data/molecule/search.json?q={quote(name,safe="")}&limit=1')
    mol=((j or {}).get('molecules') or [None])[0]
    if not mol:return None
    cid=mol.get('molecule_chembl_id')
    if not cid:return None
    mech=get(f'https://www.ebi.ac.uk/chembl/api/data/mechanism.json?molecule_chembl_id={quote(cid)}')
    return {'id':cid,'max_phase':mol.get('max_phase'),
            'mechanisms':[x.get('mechanism_of_action') for x in (mech or {}).get('mechanisms',[]) if x.get('mechanism_of_action')],
            'url':f'https://www.ebi.ac.uk/chembl/compound_report_card/{cid}/',
            'verification':'résultat de recherche textuelle ; identité à confirmer'}


def trials(name):
    j=get(f'https://clinicaltrials.gov/api/v2/studies?query.intr={quote(name,safe="")}&pageSize=6')
    result=[]
    for s in (j or {}).get('studies',[]):
        p=s.get('protocolSection',{})
        result.append({'id':p.get('identificationModule',{}).get('nctId'),
                       'titre':p.get('identificationModule',{}).get('briefTitle'),
                       'statut':p.get('statusModule',{}).get('overallStatus')})
    return {'liste':result,'studies':(j or {}).get('studies',[])}

_admet_model=None
_admet_error=None
_admet_model_lock=threading.Lock()

def admet_ai(smiles):
    global _admet_model, _admet_error
    if not USE_ADMET:
        _admet_error='désactivé par USE_ADMET_AI=0'
        return {}
    try:
        if _admet_model is None:
            with _admet_model_lock:
                if _admet_model is None:
                    from admet_ai import ADMETModel
                    _admet_model=ADMETModel()
        result=_admet_model.predict(smiles=smiles)
        _admet_error=None
        return {str(k):round(float(v),4) for k,v in result.items() if 'percentile' not in str(k).lower() and isinstance(v,(int,float))}
    except Exception as exc:
        _admet_error=f'{type(exc).__name__}: {str(exc)[:220]}'
        print('ADMET-AI non disponible :',_admet_error);return {}


def screening_index(parent_alerts,products,admet=None,label=None):
    return score_detail(parent_alerts,products,admet,label)


def pathway(smiles,max_products=18):
    res=generate(smiles,generations=1,max_products=max_products,reference_example=False)
    bundle=load_model(MODEL_PATH)
    results=[]
    for prod in res['products']:
        p=prod.copy()
        p['nom']=f'M{prod["id"]}' if prod['rule']!='reference_napqi' else 'NAPQI (référence)'
        p['masse_g_mol']=round(profile(prod['smiles'])['mass_da'],3)
        p['alertes_structurales']=detect(prod['smiles'])
        p['probabilite_detection']=predict(bundle,smiles,prod['smiles'])
        p['probabilite_apparition_in_vivo']=None
        p['fraction_dose']=None
        p['quantite_mg']=None
        p['epistemologie']='exemple documenté' if p['rule']=='reference_napqi' else 'transformation structurale candidate'
        results.append(p)
    # A genuinely trained/usable detector can rank candidates by assay detection, not in-vivo formation.
    if any(v['probabilite_detection'] is not None for v in results):
        results.sort(key=lambda v: (v['probabilite_detection'] is None, -(v['probabilite_detection'] or 0)))
        for idx,v in enumerate(results,1):v['rang_detection_modele']=idx if v['probabilite_detection'] is not None else None
    return {'metabolites':results,'tronque':res['truncated'],
            'detection_model':({k:v for k,v in bundle.items() if k not in ('model','calibrator')} if bundle else None),
            'note_quantite':'La quantité ne peut être déduite de la structure ni de la probabilité de détection. Utilisez le simulateur avec une fraction de dose renseignée et justifiée.',
            'note_proba':'Sans jeu expérimental annoté et modèle validé, aucune probabilité biologique n’est attribuée. Les règles énumèrent seulement des possibilités.'}


def build_from_data(name, identity, d):
    sm=identity['smiles']; props=identity['properties']
    fda=d.get('openfda') or {};ch=d.get('chembl') or {};ad=d.get('admet_ai') or {}
    lab=fda.get('label') or {}
    nd='Non renseigné dans les sources interrogées.'
    pick=lambda keys: ' · '.join(f'{k}: {ad[k]}' for k in keys if k in ad) or nd
    al=[]
    if lab.get('boxed_warning'):
        al.append({'source':'FDA · notice','titre':'Mise en garde encadrée','detail':lab['boxed_warning'][:500],'gravite':'eleve'})
    if lab.get('contraindications'):
        al.append({'source':'FDA · notice','titre':'Contre-indications documentées','detail':lab['contraindications'][:500],'gravite':'modere'})
    for t in (d.get('clinicaltrials') or [])[:3]:
        al.append({'source':'ClinicalTrials.gov','titre':f"{t['id']}: {t['statut']}",
                   'detail':t['titre'],'gravite':'N/D'})
    if not al:al.append({'source':'Aucune donnée officielle récupérée','titre':'Absence de résultat ≠ absence de risque',
                         'detail':'Consultez le RCP, l’ANSM, l’EMA et le FDA label.','gravite':'N/D'})
    tox=[]
    endpoint_keys=['hERG','AMES','DILI','ClinTox','Carcinogens_Lagunin']
    for key in endpoint_keys:
        val=ad.get(key)
        if isinstance(val,(int,float)) and 0<=val<=1:
            lvl='eleve' if val>=.7 else 'modere' if val>=.4 else 'faible'
            tox.append({'endpoint':key,'niveau':lvl,
                        'detail':f'Sortie du classifieur ADMET-AI : {val:.3f} (à vérifier : nature de l’endpoint et calibration).',
                        'origine':'modèle ADMET-AI'})
    p=pathway(sm)
    parent_alerts=detect(sm)
    score=screening_index(parent_alerts,p['metabolites'],ad,lab if fda.get('identity_confidence')=='nom générique égal' else None)
    daily=d.get('dailymed')
    evidences=source_texts(fda,daily)
    patient=patient_profiles(evidences)
    pkdocs=pk_evidence(evidences)
    fraction_evidence=extract_recovery(evidences,identity['name'],p['metabolites'])
    for met in p['metabolites']:
        met['fractions_documentees']=[x for x in fraction_evidence if x['smiles']==met['smiles']]
    # Only evidence-based dose equivalents are generated; no free-form "formation probability".
    publication_refs=d.get('europe_pmc') or []
    etat_sources={
       'PubChem':'identité trouvée' if identity.get('cid') else 'identité non confirmée par PubChem',
       'FDA':'notice générique récupérée' if fda.get('retrieved') else 'non validée : correspondance ou service à vérifier',
       'DailyMed':'notice structurée récupérée' if daily else 'non validée : correspondance ou service à vérifier',
       'Europe PMC':'références trouvées' if publication_refs else 'non trouvées / indisponibles',
       'ClinicalTrials.gov':'études trouvées' if d.get('clinicaltrials') else 'non trouvées / indisponibles',
       'ADMET-AI':'modèle actif' if ad else 'non activé / indisponible'
    }
    label_sources=[{'n':'DailyMed · étiquetage US','u':daily['url']}] if daily else []
    pop=lambda *v:{'niveau':'N/D','detail':' '.join(str(x) for x in v if x) or nd}
    sources=[]
    if identity['pubchem_url']:sources.append({'n':'PubChem · identité vérifiée','u':identity['pubchem_url']})
    if ch:sources.append({'n':'ChEMBL · recherche textuelle à vérifier','u':ch['url']})
    if fda.get('retrieved'):sources.append({'n':'FDA · notice américaine','u':fda['url']})
    sources.extend(label_sources)
    if publication_refs:sources.append({'n':'Europe PMC · références bibliographiques','u':publication_refs[0]['url']})
    if d.get('clinicaltrials'):sources.append({'n':'ClinicalTrials.gov','u':f'https://clinicaltrials.gov/search?intr={quote(name,safe="")}'})
    phys=[{'k':k,'v':str(v)} for k,v in props.items() if k!='SMILES']
    return {'nom':identity['name'],'classe':'; '.join(ch.get('mechanisms') or []) or 'Classe non établie',
            'identite':identity,
            'resume':f"{identity['name']} · SMILES : {sm}. {len(p['metabolites'])} produits de transformation potentiels énumérés (ni confirmés ni quantifiés).",
            'alertes':al,'pk':{'physico':phys,'absorption':pick(['Bioavailability_Ma','HIA_Hou']),
            'distribution':pick(['BBB_Martins','PPBR_AZ','VDss_Lombardo']),
            'metabolisme':'Enzymes spécifiques non confirmées ; voir les voies candidates et les données du modèle.',
            'elimination':pick(['Half_Life_Obach','Clearance_Hepatocyte_AZ']) if ad else (lab.get('pharmacokinetics') or nd)},
            'metabolites':p['metabolites'],'metabolisme_meta':{k:v for k,v in p.items() if k!='metabolites'},
            'pk_preuves':pkdocs,
            'quantification_auto':{'fractions_retrouvees':fraction_evidence,'conversion':
                   'Dose équivalente du parent possible pour les fractions explicites ; masse du métabolite et quantité réellement formée non déduites sans base molaire documentée.',
                   'statut': 'données repérées — validation humaine nécessaire' if fraction_evidence else 'aucune fraction exploitable trouvée dans les notices consultées',
                   'sources_consultees':sorted({v['source'] for v in evidences}),
                   'passages_quantitatifs_a_verifier':quantitative_clues(evidences),
                   'note':'Les études cliniques sont recherchées comme références ; aucune fraction ne leur est automatiquement attribuée sans un résultat interprétable.'},
            'bibliographie_metabolisme':publication_refs,
            'etat_sources':etat_sources,
            'etudes_resultats_metaboliques':d.get('trial_results') or [],
            'toxicite':tox,'admet_endpoints':ad,'alertes_parent':parent_alerts,'score':score,
            'profils':patient,
            'sources':sources,'modeles':{'rdkit':'actif · règles hypothétiques',
                'admet_ai':'actif' if ad else 'non activé / indisponible',
                'gloryx':('API disponible sur demande ; exécution non encore vérifiée' if os.getenv('USE_GLORYX','0')=='1' else 'NON intégré'),
                'detection_metabolites':'actif' if p['detection_model'] and p['detection_model']['usable'] else 'non validé / absent'},
            'analyse_type':'criblage exploratoire non clinique'}


def collect(name):
    aliases=PARENT_ALIASES.get(name.casefold(),[])
    en=aliases[0] if aliases else name
    with cf.ThreadPoolExecutor(max_workers=5) as ex:
        ff={'openfda':ex.submit(openfda,en),
            'chembl':ex.submit(chembl,en),
            'clinicaltrials':ex.submit(trials,en),
            'dailymed':ex.submit(dailymed,en),
            'europe_pmc':ex.submit(europe_pmc,en)}
        out={key:f.result() for key,f in ff.items()}
    trials_pack=out.get('clinicaltrials') or {}
    if isinstance(trials_pack,dict):
        out['trial_results']=trial_metabolic_outcomes(trials_pack.get('studies',[]))
        out['clinicaltrials']=trials_pack.get('liste',[])
    return out


def _report_cache_key(name: str, online: bool, use_admet: bool, doc_consent: bool):
    """Canonicalize DCI labels, NEVER case-fold SMILES (case carries chemistry)."""
    import unicodedata
    from rdkit import Chem, rdBase
    raw = name.strip()
    with rdBase.BlockLogs():
        parsed = Chem.MolFromSmiles(raw)
    if parsed is not None:
        try:
            normalized = 'SMILES:' + canonical(raw)
        except ValueError:
            normalized = 'RAW:' + raw
    else:
        normalized = 'NOM:' + ''.join(
            ch for ch in unicodedata.normalize('NFKD', raw.casefold())
            if not unicodedata.combining(ch)
        )
        normalized = ' '.join(normalized.split())
    return normalized, online, use_admet, doc_consent


@app.get('/api/resolve')
def resolve(query:str=Query(...,min_length=1,max_length=1500)):
    try:return identify(query, online=ONLINE)
    except ValueError as e:raise HTTPException(422,str(e))

@app.get('/api/report')
def report(name:str=Query(...,min_length=1,max_length=1500), doc_consent:bool=True):
    name=name.strip()
    key=_report_cache_key(name,ONLINE,USE_ADMET,doc_consent)
    cached=CACHE.get(key)
    if cached and time.time()-cached[0]<TTL:return cached[1]
    try:
        identity=identify(name,online=ONLINE)
        query_name=identity['name']
        # Do not query clinical medicines databases for unidentified novel SMILES.
        documented=doc_consent and (identity['cid'] is not None or identity['input_type']=='nom')
        d=collect(query_name) if ONLINE and documented else {}
        d['admet_ai']=admet_ai(identity['smiles'])
        out=build_from_data(query_name,identity,d)
        # METAINDICE_V31_20261119 — indice de signaux disponible sans ChEMBL ni RCP.
        from indice_toxicologique_v31 import evaluer_signaux_admet
        out['indice_toxicologique_v31']=evaluer_signaux_admet(out.get('admet_endpoints'), out.get('metabolites'))
        # Similarities are structural neighbors, never experimental metabolism evidence.
        out['analogues']=analogs(identity['smiles'],online=ONLINE,threshold=75,limit=8)
        out['cyp']=cyp_summary(d['admet_ai'])
        out['sites_chimiques']=atom_sites(identity['smiles'])
        out['tautomerie']=tautomer_identity(identity['smiles'])
        out['interactions_importantes_documentees']=prominent_for(identity['name'])
        out['bioactivation']={'motifs': [x for x in out['alertes_parent'] if x.get('key') in ('nitro_aromatique','nitro_aliphatique','nitroso','epoxyde','quinone','michael','hydrazine')],
            'note':'Motif de vigilance, PAS probabilité de bioactivation ou toxicité démontrée. Conditions enzymatiques et exposition inconnues.'}
        out['metabolisme_meta']['classement_enzymatique']='RDKit : familles de réactions ; isoformes spécifiques uniquement si documentées par une source fiable ou expérimentation.'
        out['metabolisme_meta']['frequence_biologique']='Indisponible sans données quantitatives mesurées (formation/récupération) ; le nombre de candidats prédits ne donne pas leur fréquence.'
        neighbors=out['analogues']['resultats']
        simmax=neighbors[0]['similarite_pct'] if neighbors else None
        out['domaine_applicabilite']={'similarite_max_locale_pubchem_pct':simmax,
          'interpretation':('Proximité structurale exploratoire — ne valide PAS le domaine d’applicabilité des classifieurs ADMET-AI ni la prédiction des CYP.' if simmax is not None else 'Aucun voisin de référence retrouvé.'),
          'validation_externe_modeles':'non évaluée dans MetaSafe V5'}
        out['cyp']['status_detail']=(_admet_error if not d['admet_ai'] else 'ADMET-AI Python API : modèle exécuté')
        out['modeles']['admet_ai']=('ACTIF · modèles réellement exécutés' if d['admet_ai'] else
                                     'NON DISPONIBLE · '+str(_admet_error or 'aucune prédiction'))
        out['analyse_type']='criblage exploratoire non clinique · V6'
        CACHE[key]=(time.time(),out)
        return out
    except ValueError as e:raise HTTPException(422,str(e))
    except Exception as e:
        print('Erreur MetaSafe:',repr(e));raise HTTPException(500,'Analyse impossible.')

@app.get('/api/structure')
def structure(smiles:str=Query(...,min_length=1,max_length=1500), highlight:str=''):
    try:
        sites=[]
        if highlight:
            if len(highlight)>300:raise ValueError('Liste d’atomes trop longue.')
            sites=[int(x) for x in highlight.split(',') if x]
            if len(sites)>150 or any(x<0 or x>=molecule(smiles).GetNumAtoms() for x in sites):
                raise ValueError('Indices d’atomes hors de la structure.')
        return Response(content=png_bytes(smiles,highlight_atoms=sites),media_type='image/png',headers={'Cache-Control':'public, max-age=86400'})
    except (ValueError,TypeError) as e:raise HTTPException(422,str(e))

class Fractions(BaseModel):
    parent_smiles:str
    dose_mg:float=Field(gt=0,le=1_000_000)
    fractions:dict[str,float]

@app.post('/api/quantity')
def quantity(data:Fractions):
    """Scénario de quantité formée: user-provided fractions OF ADMINISTERED DOSE.

    Applies only to direct one-parent-one-product transformations. No absorption,
    plasma concentration, reaction rate, or systemic exposure is predicted.
    """
    try:
        parent=canonical(data.parent_smiles)
        mol_parent=molecule(parent)
        mw_parent=profile(parent)['mass_da']
        if len(data.fractions)>40:raise ValueError('40 métabolites maximum.')
        vals=[]
        for sm,f in data.fractions.items():
            if not isinstance(f,(int,float)) or not 0<=f<=1:raise ValueError('Chaque fraction doit être dans [0,1].')
            met=canonical(sm)
            if met==parent:raise ValueError('Le parent ne peut être son propre métabolite.')
            vals.append((met,float(f)))
        total=sum(f for _,f in vals)
        if total>1.000001:raise ValueError('Les fractions de dose récupérée sont supérieures à 100 %.')
        return {'dose_mg':data.dose_mg,'fraction_totale_renseignee':round(total,4),
                'metabolites':[{'smiles':met,'fraction_dose':fr,'quantite_mg':round(data.dose_mg*fr*profile(met)['mass_da']/mw_parent,5)} for met,fr in vals],
                'nature':'SCÉNARIO SAISI PAR UTILISATEUR · PAS UNE PRÉDICTION',
                'formule':'mg métabolite = mg composé parent administré × fraction molaire de dose récupérée × (masse molaire métabolite / masse molaire parent)',
                'hypotheses':'Rendement molaire 1:1, une dose parent exprimée en masse, fractions renseignées correspondant à des fractions de dose sur base molaire. Ni cinétique ni concentration ni exposition plasmatique calculées.',
                'restant':'Fraction non assignée = parent non transformé, autres métabolites ou pertes ; signification non déterminée.'}
    except ValueError as e:raise HTTPException(422,str(e))

@app.get('/api/quantities-auto')
def quantities_auto(name:str=Query(...,min_length=1,max_length=1500),dose_mg:float=Query(100,gt=0,le=1_000_000)):
    """Automatic sourced evidence lookup; 100mg normalization by default.

    The data are dose-recovery fractions, NOT metabolite formation rates.
    """
    report_obj=report(name)
    if isinstance(report_obj,JSONResponse):return report_obj
    met=report_obj.get('quantification_auto',{})
    data=recovered_mass(report_obj['identite']['smiles'],report_obj['metabolites'],dose_mg,
        met.get('fractions_retrouvees',[]),lambda sm:profile(sm)['mass_da'])
    return {'molecule':report_obj['nom'],'dose_reference_mg':dose_mg,
            'nature_dose':'dose de normalisation hypothétique, PAS une posologie validée',
            'resultats':data,'statut':met.get('statut'),
            'avertissement':'Équivalents de dose récupérée, et non quantité formée. Aucune fraction n’est inventée ; si la base molaire est inconnue, la masse du métabolite n’est pas calculée.'}

@app.get('/api/model-status')
def model_status():
    m=load_model(MODEL_PATH)
    return {'training_enabled':ENABLE_TRAINING,'metabolite_detection':{k:v for k,v in m.items() if k not in ('model','calibrator')} if m else None,
            'note':'Un modèle non validé reste désactivé pour les probabilités.'}

@app.post('/api/train-metabolites')
async def train_metabolites(file:UploadFile=File(...)):
    if not ENABLE_TRAINING:raise HTTPException(403,'Activer ENABLE_TRAINING=1 uniquement sur une installation locale privée.')
    if not file.filename.lower().endswith('.csv'):
        raise HTTPException(422,'Un CSV expérimental est requis.')
    raw=await file.read(8_000_001)
    try:
        result=train_csv(raw,str(MODEL_PATH));CACHE.clear()
        return result
    except ValueError as e:raise HTTPException(422,str(e))


@app.get('/api/v5-status')
def v5_status():
    import importlib.util
    return {'version':'5.4.0','ocr':ocsr_status(),
            'admet':{'demanded':USE_ADMET,'installed':importlib.util.find_spec('admet_ai') is not None,
                     'model_loaded':_admet_model is not None,'error':_admet_error,
                     'note':'Le modèle peut nécessiter de télécharger ses poids lors de la première prédiction.'},
            'similarite':{'rdkit':'actif','pubchem':ONLINE,'source':'PubChem PUG REST'},
            'induction':'Non prédite par ADMET-AI standard.'}

@app.get('/api/v6-status')
def v6_status():
    """V6 stabilisation status; old /api/v5-status retained unchanged."""
    from french_rcp import OFFICIAL_CATALOG_FILE
    return {'version':'6.0.0','catalogue_bdpm_local':OFFICIAL_CATALOG_FILE.exists(),
            'rcp': 'tiers BDPM, disponibilité non garantie',
            'note':'Activation des modèles n’équivaut pas à résultat exécuté. Prototype non clinique.'}

@app.post('/api/recognize-image')
async def recognize_image(file:UploadFile=File(...)):
    if not (file.content_type or '').startswith('image/'):
        raise HTTPException(422,'Fichier image PNG, JPEG ou WEBP requis.')
    raw=await file.read(5_000_001)
    try:
        # DECIMER can be compute-intensive; avoid blocking event loop while decoding.
        import asyncio
        return await asyncio.to_thread(ocsr_recognize,raw)
    except ValueError as exc:raise HTTPException(422,str(exc))
    except RuntimeError as exc:raise HTTPException(503,str(exc))

@app.post('/api/recognize-image/jobs', status_code=202)
async def recognize_image_job(file: UploadFile = File(...)):
    """Launch DECIMER without holding open an HTTP request for model loading."""
    if (file.content_type or '') not in ('image/png', 'image/jpeg', 'image/webp'):
        raise HTTPException(422, 'Image PNG, JPEG ou WEBP requise.')
    raw = await file.read(5_000_001)
    try:
        return start_ocr_job(raw)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))


@app.get('/api/recognize-image/jobs/{job_id}')
def recognize_image_job_status(job_id: str):
    response = read_ocr_job(job_id)
    if response is None:
        raise HTTPException(404, 'Analyse OCR introuvable ou expirée.')
    return response


class DDIQuery(BaseModel):
    mol_smiles:str=Field(min_length=1,max_length=1500)
    mol_name:str|None=None
    co_medication:str=Field(min_length=1,max_length=300)

@app.post('/api/interactions')
def assess_interactions(body:DDIQuery):
    """Known literature/RCP interactions first; otherwise cross-predict CYP hypotheses."""
    try:
        sm=canonical(body.mol_smiles)
        vals=admet_ai(sm)
        try:
            resolved=identify(sm,online=ONLINE)
            name=resolved['name']
        except Exception:
            name='Molécule inconnue'
        # Do not trust unverified labels from the browser for *documented* DDIs.
        # Only a local exact mapping or verified public structure->CID may trigger it.
        if name=='Nouvelle molécule (nom non documenté)' and (body.mol_name or '').strip():
            name=(body.mol_name or '').strip()
        grounded=(resolved.get('source','') in ('lexique local (nom non certifié DCI)','PubChem · identité exacte')
                  if 'resolved' in locals() else False)
        known=known_interaction(name,body.co_medication) if grounded else []
        pair=cyp_interactions(name,vals,body.co_medication)
        if pair['niveau']=='non interprétable' and not known:
            # Non-listed drugs can still be compared from their SMILES/structure using
            # two separately computed models. Never claim this is clinical DDI.
            try:
                other=identify(body.co_medication,online=ONLINE)
                other_sm=other['smiles']
                other_admet=admet_ai(other_sm)
                from cyp import pairwise_hypotheses
                pair=pairwise_hypotheses(vals,other_admet,body.co_medication)
                pair['identite_comedicament']=other.get('name')
            except (ValueError,KeyError):
                pair={'alertes':[],'niveau':'non interprétable',
                      'note':'Comédicament introuvable dans le répertoire et structure non résolue. Entrer son SMILES pour effectuer une comparaison exploratoire.'}
        return {'nom_mol':name,'co_medication':body.co_medication,'alertes_documentees':known,
                'cyp':cyp_summary(vals),'comparaison':pair,
                'model_status':_admet_error if not vals else 'ADMET-AI calculé',
                'avertissement':'Les interactions documentées sont propres à une paire exacte de médicaments ; les hypothèses CYP ne prédisent pas la gravité ni la fréquence clinique.'}
    except ValueError as exc:raise HTTPException(422,str(exc))


@app.get('/api/cyp-references')
def cyp_references():
    return {'examples':sorted(CYP_REFERENCES),'note':'Liste restreinte d’exemples tirés des tableaux FDA, non exhaustive.'}

from fusion_api import router as fusion_router
app.include_router(fusion_router)

from ordonnance_v3 import router as ordonnance_router
app.include_router(ordonnance_router)
from cyp_ordonnance_v4 import router as cyp_v4_router
app.include_router(cyp_v4_router)


from ocr_identity import router as ocr_identity_router
app.include_router(ocr_identity_router)
from documentation_ocr import router as documentation_ocr_router
app.include_router(documentation_ocr_router)

# CYPstrate : route API placée avant la route catch-all statique
from cypstrate_connector import router as cypstrate_router
app.include_router(cypstrate_router)

# SyGMa : enregistrer avant le service statique
from sygma_connector import router as sygma_router
app.include_router(sygma_router)


# Fusion des métabolites : API ajoutée AVANT le montage de l'interface statique
from metabolite_fusion_v3 import router as fusion_v3_router
app.include_router(fusion_v3_router)

from pharma_safety import router as pharma_safety_router
app.include_router(pharma_safety_router)

from metabolites_principaux import router as metabolites_principaux_router
app.include_router(metabolites_principaux_router)

app.mount('/', StaticFiles(directory=str(APP_DIR/'public'),html=True),name='static')

# CYPstrate — predictions exploratoires, soumission explicite uniquement
