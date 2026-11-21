import io
import pytest
from fastapi.testclient import TestClient
from chemistry_standardization import tautomer_identity,tautomer_key
from similarity import compare_tautomers,analogs
from ddi_evidence import known_interaction,prominent_for
from alerts import detect
from scoring import score_detail
import app

client=TestClient(app.app)


def test_tautomer_standardization_same_identity():
    keto='O=c1[nH]cccc1';enol='Oc1ncccc1'
    assert tautomer_key(keto)==tautomer_key(enol)
    raw=compare_tautomers(keto,enol)
    assert raw['tanimoto_brut']<1
    assert raw['tanimoto_tautomeres']==1
    assert raw['tautomerie_compatible']


def test_structural_neighbors_explain_no_biological_probability():
    r=analogs('CC(=O)Nc1ccc(O)cc1',online=False)
    assert r['resultats']
    assert all('tanimoto_tautomeres_pct' in a for a in r['resultats'])
    assert all('hypothese_metabolisme' in a for a in r['resultats'])


def test_nitro_motif_context():
    metronidazole='Cn1c([N+](=O)[O-])cnc1CCO'
    a=detect(metronidazole)
    assert any(x['key']=='nitro_aromatique' for x in a)
    assert any('NO2' in x['note'] for x in a)
    assert not detect('CCO')
    s=score_detail(a,[],{},None)
    assert s['score_securite_0_100'] is None
    assert s['score_vigilance_0_100'] is None


def test_curated_ddi_with_evidence_and_non_cyp_mechanism():
    rules=known_interaction('métronidazole','alcool')
    assert rules and len(rules[0]['sources'])>=1
    assert 'discut' in rules[0]['detail']
    assert known_interaction('sildenafil','nitroglycerine')[0]['mecanisme'].startswith('pharmacodynamique')
    assert known_interaction('paracétamol','alcool')==[]


def test_curated_ddi_visible_for_known_drug():
    r=prominent_for('métronidazole')
    assert any(x['avec']=='alcool' for x in r)


def test_any_molecule_pairwise_cyp_hypothesis(monkeypatch):
    monkeypatch.setattr(app,'admet_ai',lambda sm:{'CYP3A4_Veith':.8,'CYP3A4_Substrate_CarbonMangels':.9})
    monkeypatch.setattr(app,'ONLINE',False)
    r=client.post('/api/interactions',json={'mol_smiles':'CCO','mol_name':'molécule inconnue','co_medication':'CCN'})
    assert r.status_code==200
    assert r.json()['comparaison']['niveau']=='hypothèses CYP uniquement'
    assert r.json()['alertes_documentees']==[]


def test_new_status():
    r=client.get('/api/v5-status')
    assert r.json()['version']=='5.4.0'
    assert 'biotransformer' not in r.json()


def test_js_bindings_present():
    from pathlib import Path
    html=(Path(__file__).resolve().parents[1]/'public'/'index.html').read_text()
    assert 'btImport' not in html and 'tautomere_canonique' in html


def test_metronidazole_image_smiles_maps_to_documented_name(monkeypatch):
    from identity import identify
    s='CC1=NC=C(N1CCO)[N+](=O)[O-]'
    identity=identify(s,online=False)
    assert identity['name']=='métronidazole'
    assert any(x['avec']=='alcool' for x in prominent_for(identity['name']))


def test_known_ddi_not_triggered_by_forged_name(monkeypatch):
    monkeypatch.setattr(app,'ONLINE',False)
    monkeypatch.setattr(app,'admet_ai',lambda _: {})
    r=client.post('/api/interactions',json={'mol_smiles':'CC(=O)Nc1ccc(O)cc1',
             'mol_name':'métronidazole','co_medication':'alcool'})
    assert r.status_code==200
    assert not r.json()['alertes_documentees']
