"""Tests de non-régression sur les principales anomalies rapportées."""
import json
from unittest.mock import patch

import french_rcp as fr
import identity
import regulatory_safety
from outils.charger_bdpm import build_catalog


def test_import_bdpm_officiel_separe_mono_et_association():
    lines=(
        '62730426\tATORVASTATINE TEVA 80 mg, comprimé pelliculé\tcomprimé\torale\tAutorisation active\tNationale\tCommercialisée\n'
        '62730427\tATORVASTATINE / AMLODIPINE 10 mg/5 mg\tcomprimé\torale\tAutorisation active\tNationale\tCommercialisée\n'
    ).encode('utf-8')
    comp=(
        '62730426\tcomprimé\t1234\tATORVASTATINE CALCIQUE TRIHYDRATÉE\t80 mg\t1 comprimé\tSA\t1\n'
        '62730427\tcomprimé\t1234\tATORVASTATINE CALCIQUE TRIHYDRATÉE\t10 mg\t1 comprimé\tSA\t1\n'
        '62730427\tcomprimé\t5678\tAMLODIPINE\t5 mg\t1 comprimé\tSA\t1\n'
    ).encode('utf-8')
    items=build_catalog(lines,comp)
    assert len(items)==2
    matches=fr._lookup_by_composition(items,fr.normalized_names('atorvastatin'))
    assert [str(row['cis']) for row in matches]==['62730426']


def test_rcp_selection_officielle_fournit_profils_et_risques(monkeypatch):
    catalog=[{'cis':'62730426','elementPharmaceutique':'ATORVASTATINE TEVA 80 mg, comprimé',
              'statusAutorisation':'Autorisation active','etatComercialisation':'Commercialisée',
              'composition':[{'denominationSubstance':'ATORVASTATINE CALCIQUE TRIHYDRATÉE','natureComposant':'SA'}]}]
    sections=[
        {'id':'2','titre':'Composition','contenu':'<p>Atorvastatine 80 mg</p>'},
        {'id':'4.2','titre':'Posologie','contenu':'<p>Personnes âgées : efficacité comparable après 70 ans.</p>'},
        {'id':'4.3','titre':'Contre-indications','contenu':'<p>Affection hépatique évolutive.</p>'},
        {'id':'4.4','titre':'Mises en garde','contenu':'<p>Une rhabdomyolyse a été rapportée.</p>'},
        {'id':'4.5','titre':'Interactions','contenu':'<p>Avec acide fusidique systémique, risque de rhabdomyolyse.</p>'},
    ]
    monkeypatch.setattr(fr,'_official_catalog',lambda:catalog)
    monkeypatch.setattr(fr,'fetch_rcp_by_cis',lambda cis:{'sections':sections,'source':'BDPM','miseAJour':'2025-09-15'})
    rcp=fr.get_rcp('atorvastatine')
    assert rcp['cis']=='62730426'
    assert '70 ans' in fr.profile_extract(rcp)['age'][0]['text']
    alert=regulatory_safety.extract_rcp(rcp)
    assert any('Rhabdomyolyse' in row['titre'] for row in alert)
    assert any(row['rubrique']=='4.3' for row in alert)


def test_english_fallback_for_unlisted_french_dci(monkeypatch):
    calls=[]
    def fake_fetch(url,**kwargs):
        calls.append(url)
        if '/name/atorvastatin/' in url:
            return {'PropertyTable':{'Properties':[{'SMILES':'CCO','CID':702}]}}
        return None
    monkeypatch.setattr(identity,'fetch_json',fake_fetch)
    res=identity.identify('atorvastatine',online=True)
    assert res['cid']==702
    assert res['smiles']=='CCO'
    assert any('/name/atorvastatin/' in u for u in calls)


def test_rcp_cache_success_and_explicit_stale_note(monkeypatch,tmp_path):
    monkeypatch.setattr(fr,'_RCP_CACHE_DIR',tmp_path)
    hits=[]
    data={'sections':[{'id':'4.2','contenu':'<p>text</p>'}]}
    def fake_fetch(url):
        hits.append(url)
        return data
    monkeypatch.setattr(fr,'fetch',fake_fetch)
    assert fr.fetch_rcp_by_cis('62730426')==data
    assert fr.fetch_rcp_by_cis('62730426')==data
    assert len(hits)==1
    monkeypatch.setattr(fr,'_RCP_TTL',-1)
    def fail(url):raise fr.SourceError('serveur 429')
    monkeypatch.setattr(fr,'fetch',fail)
    stale=fr.fetch_rcp_by_cis('62730426')
    assert stale['_cache_perime'] is True


def test_regulatory_endpoint_reuses_source_for_patient_profiles(monkeypatch):
    from fusion_api import safety
    import french_rcp
    monkeypatch.setenv('USE_FRENCH_RCP','1')
    monkeypatch.setattr(french_rcp,'get_rcp',lambda name,other_names=None:{
        'cis':'62730426','drug':'ATORVASTATINE TEVA','sections':{
           '4.2':{'text':'Personnes âgées : le traitement doit être adapté.'},
           '4.3':{'text':'Affection hépatique évolutive.'},
           '4.4':{'text':'Rhabdomyolyse possible.'}},'url':'https://base-donnees-publique.medicaments.gouv.fr/medicament/62730426/extrait'})
    resp=safety('atorvastatine')
    assert resp['status']=='ok'
    assert resp['profils']['age']
    assert resp['findings']
