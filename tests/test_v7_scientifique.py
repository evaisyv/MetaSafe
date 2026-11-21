"""V7.0 guardrails; offline tests are not a clinical validation."""
import time
from pathlib import Path
from fastapi.testclient import TestClient
from rdkit import Chem
import app
from chemistry import generate
from ddi_engine_v3 import document_mentions
from rcp_structured_v3 import entries, classified_from_rcp
from cache_borne import CacheBorne

METRONIDAZOLE='Cn1c([N+](=O)[O-])cnc1CCO'
METFORMIN='CN(C)C(=N)NC(=N)N'
PARACETAMOL='CC(=O)Nc1ccc(O)cc1'

def test_nitro_does_not_generate_invalid_n_oxide():
    r=generate(METRONIDAZOLE,max_products=40)
    assert not any(m['rule']=='n_oxide' for m in r['products'])
    assert all(Chem.MolFromSmiles(m['smiles']) is not None for m in r['products'])

def test_metformin_not_misread_as_oxidizable_tertiary_amine():
    assert generate(METFORMIN,max_products=40)['products']==[]

def test_paracetamol_acetyl_group_and_napqi_reference():
    p=generate(PARACETAMOL,max_products=40)
    assert not any(m['smiles']=='O=C(CO)Nc1ccc(O)cc1' for m in p['products'])
    assert not any(m['rule']=='reference_napqi' for m in p['products'])
    demo=generate(PARACETAMOL,reference_example=True)
    assert any(m['rule']=='reference_napqi' for m in demo['products'])

def test_score_not_presented_as_validated_total(monkeypatch):
    monkeypatch.setattr(app,'ONLINE',False)
    monkeypatch.setattr(app,'USE_ADMET',False)
    app.CACHE.clear()
    r=TestClient(app.app).get('/api/report',params={'name':'paracétamol'})
    assert r.status_code==200
    d=r.json()
    assert d['score']['score_vigilance_0_100'] is None
    assert d['score']['total_visible'] is False
    assert d['score']['total_clinique_valide'] is False
    assert not any(m['rule']=='reference_napqi' for m in d['metabolites'])
    html=(Path(__file__).resolve().parents[1]/'public/index.html').read_text()
    assert 'Total sur 100 masqué' not in html and 'id="vigilanceTotal"' not in html
    assert 'Signaux de vigilance : composantes exploratoires' not in html
    assert 'const scoreCard=card(' not in html

def test_short_fer_zinc_terms_without_substring_false_positive():
    s='Diminution de l absorption avec le fer et le zinc.'
    assert document_mentions(s,['fer'],set())
    assert document_mentions(s,['zinc'],set())
    assert document_mentions('Le transfert de dose se fait autrement.',['fer'],set())==[]

def test_classified_flat_rcp_with_literal_plus_entry():
    s=('Associations déconseillées + Fer Réduction de l absorption en cas de prise concomitante. '
       '+ Zinc Réduction de la biodisponibilité après administration orale.')
    assert len(list(entries(s)))==2
    class D:
        def __init__(self,nom): self.nom=nom
    found=classified_from_rcp([D('A'),D('fer')],
        [{}, {'mode':'catalogue_local','termes':['fer'],'classes':set()}],
        [{'drug':'A','url':'https://example.org/rcp','sections':{'4.5':{'text':s}}},None])
    assert found and found['niveau']=='deconseillee'
    assert 'CONFIRMER' in found['mode_verification']

def test_no_classification_from_unclassified_mentions():
    class D:
        def __init__(self,nom): self.nom=nom
    r=classified_from_rcp([D('A'),D('fer')],[{}, {'mode':'catalogue_local','termes':['fer'],'classes':set()}],
        [{'sections':{'4.5':{'text':'Du fer est présent dans les données, sans classification explicite.'}}},None])
    assert r is None

def test_bounded_cache_ttl_lru_and_smiles_case():
    cache=CacheBorne(max_entries=2,ttl_seconds=1)
    cache['old']=(time.time()-2,1)
    assert cache.get('old') is None
    cache['a']=(time.time(),10);cache['b']=(time.time(),20)
    assert cache.get('a')[1]==10
    cache['c']=(time.time(),30)
    assert cache.get('b') is None and len(cache)==2
    assert app._report_cache_key('Paracétamol',False,False,True)==app._report_cache_key('paracetamol',False,False,True)
    assert app._report_cache_key('C',False,False,True)!=app._report_cache_key('c',False,False,True)
