import io
import os
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient
from PIL import Image
import app
import similarity
import cyp
import ocsr

client=TestClient(app.app)

def test_similarity_exact_and_neighbors():
    assert similarity.tanimoto('CCO','OCC')==1
    result=similarity.analogs('CC(=O)Nc1ccc(O)cc1',online=False)
    assert result['resultats']
    assert all(0<=r['similarite_pct']<=100 for r in result['resultats'])
    assert all(r['smiles']!='CC(=O)Nc1ccc(O)cc1' for r in result['resultats'])
    assert 'probabilité' in result['note']

def test_pubchem_similarity_candidate_recomputed(monkeypatch):
    monkeypatch.setattr(similarity,'pubchem_candidates',lambda *a,**kw:([{'CID':111,'SMILES':'CCOc1ccc(NC(C)=O)cc1','IUPACName':'phenacetin'}],None))
    r=similarity.analogs('CC(=O)Nc1ccc(O)cc1',online=True)
    assert any(x['cid']==111 and 0<x['similarite']<1 for x in r['resultats'])

def test_cyp_missing_not_zero():
    x=cyp.summarize({})
    assert x['statut'] != 'actif'
    assert all(row['substrat']['valeur'] is None and row['inhibiteur']['valeur'] is None for row in x['enzymes'])
    assert all(row['inducteur']['valeur'] is None for row in x['enzymes'])

def test_cyp_endpoints_are_separate():
    r=cyp.summarize({'CYP3A4_Veith':.86,'CYP3A4_Substrate_CarbonMangels':.64})
    row=next(z for z in r['enzymes'] if z['enzyme']=='CYP3A4')
    assert row['substrat']['valeur']==.64
    assert row['inhibiteur']['valeur']==.86
    assert row['inducteur']['valeur'] is None

def test_cyp_possible_ddi_and_not_guaranteed():
    v={'CYP3A4_Veith':.8}
    r=cyp.interactions('novel',v,'midazolam')
    assert any(z['enzyme']=='CYP3A4' for z in r['alertes'])
    assert 'PAS' in r['note']
    assert cyp.interactions('novel',{},'midazolam')['alertes']==[]

def test_ocr_valid_image_mock_decoder():
    im=Image.new('RGB',(300,160),'white');bio=io.BytesIO();im.save(bio,format='PNG')
    x=ocsr.recognize(bio.getvalue(),decoder=lambda fn:'CCO')
    assert x['smiles']=='CCO' and x['certitude'] is None
    assert 'VÉRIFIER' in x['statut']

def test_ocr_rejects_non_image():
    with pytest.raises(ValueError):ocsr.prepare_image(b'not image')

def test_ocr_rejects_invalid_smiles_from_decoder():
    im=Image.new('RGB',(300,160));bio=io.BytesIO();im.save(bio,format='PNG')
    with pytest.raises(ValueError):ocsr.recognize(bio.getvalue(),decoder=lambda fn:'not a molecule')

def test_v5_status_and_ocr_backend_not_faked():
    d=client.get('/api/v5-status').json()
    assert d['admet']['demanded']
    assert d['version']=='5.4.0'
    assert d['ocr']['verification_obligatoire']

def test_upload_invalid_file():
    r=client.post('/api/recognize-image',files={'file':('sample.txt',b'hello','text/plain')})
    assert r.status_code==422

def test_offline_report_contains_v5(monkeypatch):
    monkeypatch.setattr(app,'ONLINE',False)
    monkeypatch.setattr(app,'USE_ADMET',False)
    monkeypatch.setattr(app,'CACHE',{})
    r=client.get('/api/report',params={'name':'CC(=O)Nc1ccc(O)cc1'})
    assert r.status_code==200, r.text[:300]
    x=r.json()
    assert x['analogues']['resultats']
    assert x['cyp']['statut']!='actif'
    assert x['sites_chimiques']
    assert x['identite']['smiles']

def test_interaction_endpoint_without_model(monkeypatch):
    monkeypatch.setattr(app,'USE_ADMET',False)
    r=client.post('/api/interactions',json={'mol_smiles':'CCO','co_medication':'midazolam'})
    assert r.status_code==200
    assert not r.json()['comparaison']['alertes']
