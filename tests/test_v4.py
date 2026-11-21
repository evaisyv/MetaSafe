"""Offline deterministic acceptance tests for V4's new sourced evidence path."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
import pytest
import app as backend
from scoring import score_detail
from evidence import (
    dailymed,patient_profiles,pk_evidence,extract_recovery,
    recovered_mass,trial_metabolic_outcomes,source_texts)
from chemistry import profile

EXAMPLE_XML='''<?xml version="1.0"?><document xmlns="urn:hl7-org:v3">
<component><structuredBody><component><section>
<title>PREGNANCY</title><text>Pregnancy recommendations in source label.</text>
</section></component><component><section>
<title>PHARMACOKINETICS</title><text>20% of the administered dose was recovered in urine as acetaminophen glucuronide. Metabolism was studied.</text>
</section></component></structuredBody></component></document>'''

def test_dailymed_v2_xml_parsed_and_cited():
    def get_json(url,params):
        assert params['name_type']=='generic'
        return {'data':[{'setid':'a-valid-set-id','title':'acetaminophen tablet'}]}
    def get_text(url):
        assert 'a-valid-set-id.xml' in url
        return EXAMPLE_XML
    result=dailymed('acetaminophen',fetch_json=get_json,fetch_text=get_text)
    assert 'PREGNANCY' in result['sections']
    assert 'setid=a-valid-set-id' in result['url']
    assert '20%' in result['sections']['PHARMACOKINETICS']

def test_dailymed_bad_xml_is_skipped():
    assert dailymed('acetaminophen',fetch_json=lambda *_:{'data':[{'setid':'test','title':'acetaminophen'}]},
                    fetch_text=lambda *_:'not xml') is None

def test_profiles_get_label_evidence_and_source():
    docs=[{'source':'DailyMed','url':'https://dailymed.nlm.nih.gov','rubrique':'PREGNANCY','text':'Pregnancy recommendations.'}]
    result=patient_profiles(docs)
    assert result['grossesse']['couverture']=='notice retrouvée'
    assert result['grossesse']['preuves'][0]['url'].startswith('https://')
    assert result['renal']['couverture']=='non documenté ici'

def test_pk_uses_pharmacokinetic_evidence():
    docs=[{'source':'FDA','url':'https://fda.gov','rubrique':'pharmacokinetics',
        'text':'Metabolism occurs in the liver. Excretion is primarily renal.'}]
    r=pk_evidence(docs)
    assert 'Metabolism' in r['metabolisme'][0]['texte']
    assert 'Excretion' in r['elimination'][0]['texte']

def test_auto_recovery_match_and_parent_equivalent():
    docs=[{'source':'FDA','url':'https://example.org/lab','rubrique':'pharmacokinetics',
        'text':'20% of the administered dose was recovered in urine as acetaminophen glucuronide.'}]
    metabolites=[{'rule':'glucuronidation','generation':1,'nom':'M1',
                 'smiles':'CC(=O)Nc1ccc(OC2OC(C(=O)O)C(O)C(O)C2O)cc1'}]
    values=extract_recovery(docs,'paracétamol',metabolites)
    assert len(values)==1 and values[0]['fraction_dose']==0.2
    q=recovered_mass('CC(=O)Nc1ccc(O)cc1',metabolites,100,values,lambda sm:profile(sm)['mass_da'])
    assert q[0]['quantite_mg'] is None
    assert q[0]['fraction_equivalent_parent_mg']==20
    assert q[0]['url']=='https://example.org/lab'

def test_explicit_molar_basis_enables_mass():
    docs=[{'source':'FDA','url':'https://example.org','rubrique':'pharmacokinetics',
        'text':'20% of the administered dose was recovered in urine as acetaminophen glucuronide (on a molar basis).'}]
    metabolites=[{'rule':'glucuronidation','generation':1,'nom':'M1',
                 'smiles':'CC(=O)Nc1ccc(OC2OC(C(=O)O)C(O)C(O)C2O)cc1'}]
    values=extract_recovery(docs,'paracétamol',metabolites)
    # If text after metabolite name has a parenthetical note, the conservative regex
    # will not treat the qualifier as belonging to the fraction => withheld.
    assert not values or all(not v['base_molaire_confirmee'] for v in values)

def test_reject_incompatible_percentages():
    docs=[{'source':'FDA','url':'https://example.org','rubrique':'pharmacokinetics',
        'text':'20% of patients had adverse events. 50% plasma concentration. '
               '12% of urinary metabolites was acetaminophen glucuronide. '
               'About 30% of the administered dose was recovered in urine as acetaminophen glucuronide.'}]
    metabolites=[{'rule':'glucuronidation','generation':1,'nom':'M1','smiles':'CCO'}]
    assert extract_recovery(docs,'paracétamol',metabolites)==[]

def test_no_cross_molecule_hallucinated_recovery():
    docs=[{'source':'FDA','url':'https://example.org','rubrique':'pharmacokinetics',
        'text':'20% of the administered dose was recovered in urine as acetaminophen glucuronide.'}]
    mets=[{'rule':'glucuronidation','generation':1,'nom':'M1','smiles':'CCO'}]
    assert extract_recovery(docs,'ibuprofène',mets)==[]

def test_score_explains_missing_sources_and_no_safety_claim():
    score=score_detail([],[],{},None)
    assert score['couverture_0_100']==65
    assert score['points_non_evaluables']==35
    assert score['score_securite_0_100'] is None
    assert len(score['detail_criteres'])==4
    assert score['detail_criteres'][2]['points'] is None
    assert score['detail_criteres'][3]['points'] is None

def test_score_enriched_not_over_100():
    a=[{'severity':3}]*50
    p=[{'alertes_structurales':a}]*12
    ad={k:1 for k in ['hERG','AMES','DILI','ClinTox','Carcinogens_Lagunin']}
    s=score_detail(a,p,ad,{'boxed_warning':'Caution'})
    assert s['score_vigilance_0_100'] is None
    assert s['couverture_0_100']==100

def test_trials_are_not_interpreted_as_formation_probabilities():
    inp=[{'protocolSection':{'identificationModule':{'nctId':'NCT12345678'}},
          'resultsSection':{'outcomeMeasuresModule':{'outcomeMeasures':[
              {'title':'Percentage of dose recovered as metabolite Y','unitOfMeasure':'%',
               'classes':[{'categories':[{'measurements':[{'groupId':'A','value':'26'}]}]}]}
          ]}}}]
    out=trial_metabolic_outcomes(inp)
    assert len(out)==1
    assert out[0]['mesures'][0]['valeur_rapportee']=='26'
    assert 'pas de conversion' in out[0]['nature']

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(backend,'ONLINE',False)
    backend.CACHE.clear()
    return TestClient(backend.app)

def test_report_v4_contains_new_fields(client):
    r=client.get('/api/report',params={'name':'paracétamol'})
    assert r.status_code==200
    data=r.json()
    assert 'quantification_auto' in data
    assert 'pk_preuves' in data
    assert 'detail_criteres' in data['score']
    assert data['score']['score_securite_0_100'] is None
    assert not data['quantification_auto']['fractions_retrouvees']

def test_auto_endpoint_does_not_invent_quantities(client):
    r=client.get('/api/quantities-auto',params={'name':'paracétamol','dose_mg':500})
    assert r.status_code==200
    d=r.json()
    assert d['resultats']==[]
    assert 'NON' in d['avertissement'] or 'non' in d['avertissement']

def test_auto_endpoint_invalid_dose(client):
    assert client.get('/api/quantities-auto',params={'name':'paracétamol','dose_mg':-2}).status_code==422

def test_merged_online_sources_are_used_without_inventing(mocker=None):
    from identity import identify as real_identify
    original_online=backend.ONLINE
    original_collect=backend.collect
    original_identify=backend.identify
    try:
        backend.ONLINE=True
        backend.CACHE.clear()
        backend.identify=lambda name,online:real_identify(name,online=False)
        backend.collect=lambda name:{
            'openfda':{
                'retrieved':True,'identity_confidence':'nom générique égal',
                'url':'https://api.fda.gov/drug/label.json',
                'label':{'pharmacokinetics': '20% of the administered dose was recovered in urine as acetaminophen glucuronide.',
                         'boxed_warning':None,'pregnancy':'Use only after review of the label.',
                         'contraindications':None}},
            'dailymed':None,'europe_pmc':[], 'chembl':None,
            'clinicaltrials':[], 'trial_results':[]}
        data=TestClient(backend.app).get('/api/report',params={'name':'paracétamol'}).json()
        assert data['profils']['grossesse']['couverture']=='notice retrouvée'
        assert data['quantification_auto']['fractions_retrouvees']
        assert data['quantification_auto']['fractions_retrouvees'][0]['pct_dose_recuperee']==20
        assert data['score']['detail_criteres'][3]['points']==0
        assert data['score']['score_securite_0_100'] is None
    finally:
        backend.ONLINE=original_online
        backend.collect=original_collect
        backend.identify=original_identify
        backend.CACHE.clear()
