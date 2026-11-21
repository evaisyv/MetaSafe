import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import pytest
from fastapi.testclient import TestClient
import app as backend
from identity import identify
from chemistry import canonical
from learning_metabolites import train_csv

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(backend,'ONLINE',False)
    backend.CACHE.clear()
    return TestClient(backend.app)

def test_names_and_smiles_join_offline():
    name=identify('paracétamol',online=False)
    structure=identify('CC(=O)Nc1ccc(O)cc1',online=False)
    assert name['smiles']==structure['smiles']
    assert name['name']==structure['name']=='paracétamol'
    assert name['dci_status']=='non vérifiée auprès du registre OMS'

def test_aspirin_french_name():
    assert 'Oc1' in identify('aspirine',online=False)['smiles']

def test_new_molecule_novel_structure():
    data=identify('CCCNC',online=False)
    assert data['cid'] is None and data['input_type']=='SMILES'
    assert data['name'].startswith('Nouvelle molécule')

def test_finasteride_formula():
    assert identify('finastéride',online=False)['properties']['MolecularFormula']=='C23H36N2O2'

def test_bad_input(client):
    r=client.get('/api/report',params={'name':'zzzznotknown'})
    assert r.status_code==422

def test_report_has_metabolites_and_2d(client):
    r=client.get('/api/report',params={'name':'paracétamol'})
    assert r.status_code==200
    data=r.json()
    assert data['identite']['smiles']=='CC(=O)Nc1ccc(O)cc1'
    assert data['metabolites']
    assert not any(p['rule']=='reference_napqi' for p in data['metabolites'])
    assert all(p['probabilite_apparition_in_vivo'] is None for p in data['metabolites'])
    assert all(p['quantite_mg'] is None for p in data['metabolites'])
    image=client.get('/api/structure',params={'smiles':data['metabolites'][0]['smiles']})
    assert image.status_code==200 and image.headers['content-type']=='image/png'
    assert image.content.startswith(b'\x89PNG')

def test_no_model_no_probability(client):
    r=client.get('/api/report',params={'name':'CCO'}).json()
    assert r['score']['score_securite_0_100'] is None
    assert r['metabolisme_meta']['note_proba']

def test_quantity_stoichiometric(client):
    parent='CCO';product='CC=O'
    payload={'parent_smiles':parent,'dose_mg':100,'fractions':{product:0.2}}
    r=client.post('/api/quantity',json=payload)
    assert r.status_code==200
    d=r.json()
    assert d['nature'].startswith('SCÉNARIO')
    assert 19<d['metabolites'][0]['quantite_mg']<20

def test_quantity_sum_over_100_rejected(client):
    r=client.post('/api/quantity',json={'parent_smiles':'CCO','dose_mg':100,
                                       'fractions':{'CC=O':.9,'CC(=O)O':.5}})
    assert r.status_code==422

def test_quantity_negative_or_large_dose_rejected(client):
    r=client.post('/api/quantity',json={'parent_smiles':'CCO','dose_mg':-20,'fractions':{'CC=O':.5}})
    assert r.status_code==422

def test_training_off_by_default(client):
    r=client.post('/api/train-metabolites',files={'file':('train.csv',b'not,a,training,data','text/csv')})
    assert r.status_code==403

def test_training_validates_labels():
    with pytest.raises(ValueError,match='Colonnes nécessaires'):
        train_csv(b'a,b\n1,2','/tmp/this-should-not-exist.joblib')

def test_sources_not_faked_offline(client):
    r=client.get('/api/report',params={'name':'aspirine'}).json()
    assert r['sources']==[]
    assert r['modeles']['gloryx']=='NON intégré'
