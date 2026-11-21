"""Tests hors réseau de l'appariement BDPM et de la reprise du RCP officiel."""
import unittest
from pharma_safety_auto_rcp import (
    ScoreRequest, _first_party_match, _official_sections, find_rcp, compute, RCPUnavailable,
)

CIS_GENERIC = '63417060'
CIS_BRAND = '60683198'
GENERIC={'cis':63417060,'elementPharmaceutique':'SERTRALINE VIATRIS 50 mg, gélule',
         'composition':[{'denominationSubstance':'SERTRALINE', 'dosage':'50 mg'}],
         'etatComercialisation':'Commercialisée', 'statusAutorisation':'Autorisation active'}
BRAND={'cis':60683198,'elementPharmaceutique':'ZOLOFT 50 mg, gélule',
       'composition':[{'substance':'CHLORHYDRATE DE SERTRALINE'}],
       'etatComercialisation':'Commercialisée', 'statusAutorisation':'Autorisation active'}
COMBO={'cis':61234567,'elementPharmaceutique':'SERTRALINE + BUSPIRONE 50 mg/10 mg',
       'composition':[{'denominationSubstance':'SERTRALINE'}, {'denominationSubstance':'BUSPIRONE'}]}

DOC={'cis':CIS_BRAND,'type':'rcp','source':'ANSM BDPM','miseAJour':'2026-10-01',
     'sections':[
        {'id':'4.3','contenu':'<p>Contre-indication d’hypersensibilité. Prise avec un IMAO contre-indiquée.</p>'},
        {'id':'4.4','contenu':'<p>Syndrome sérotoninergique, suicidabilité et surveillance clinique.</p>'},
        {'id':'4.5','contenu':'<p>Associations contre-indiquées : IMAO.</p>'},
        {'id':'4.8','contenu':'<p>Fréquent</p><p>Nausées, tremblements, somnolence.</p><p>Rare</p><p>Convulsions.</p>'},
     ]}

HTML='''<!DOCTYPE html><html><head><title>BDPM</title></head><body>
<h1>ZOLOFT 50 mg, gélule</h1><div>COMPOSITION : sertraline sous forme de chlorhydrate</div>
<h2>Résumé des caractéristiques du produit</h2>
<h2>1. DENOMINATION DU MEDICAMENT</h2><p>ZOLOFT 50 mg, gélule</p>
<h2>2. COMPOSITION QUALITATIVE ET QUANTITATIVE</h2><p>Sertraline 50 mg</p>
<h3>4.3. Contre-indications</h3><p>Hypersensibilité à la sertraline. Contre-indication en association avec les IMAO.</p>
<h3>4.4. Mises en garde spéciales et précautions d'emploi</h3><p>Une surveillance clinique est nécessaire pour certains patients. Risque de syndrome sérotoninergique.</p>
<h3>4.5. Interactions avec d'autres médicaments et autres formes d'interactions</h3><p>Associations contre-indiquées : IMAO.</p>
<h3>4.6. Fertilité, grossesse et allaitement</h3><p>Le présent paragraphe ne doit pas contaminer l'analyse des interactions médicamenteuses.</p>
<h3>4.7. Effets sur l'aptitude à conduire</h3><p>Vigilance sur la conduite.</p>
<h3>4.8. Effets indésirables</h3><p>Très fréquent</p><p>Nausées, céphalées, diarrhée et somnolence.</p><p>Rare</p><p>Convulsions et syndrome sérotoninergique rapportés.</p>
<h3>4.9. Surdosage</h3><p>La notice du patient commence ensuite.</p>
<h2>Notice patient</h2><p>Ne jamais inclure la notice dans l'analyse des rubriques RCP.</p>
</body></html>'''

class Reply:
    def __init__(self,payload=None,status=200,is_html=False):
        self.payload=payload;self.status_code=status;self.text=payload if is_html else ''
    def raise_for_status(self):
        if self.status_code>=400:
            import requests
            exc=requests.HTTPError('HTTP '+str(self.status_code))
            exc.response=self
            raise exc
    def json(self): return self.payload

class Fake:
    def __init__(self, brand_api_success=False, html_fallback=False):
        self.brand_api_success=brand_api_success
        self.html_fallback=html_fallback
        self.calls=[]
    def __call__(self,url,params=None,**kw):
        self.calls.append((url,params))
        if url.endswith('/v1/medicaments'):
            return Reply([GENERIC,COMBO] if params.get('search')=='sertraline' else [])
        if url.endswith('/v1/generiques'):
            return Reply([{'libelle':'SERTRALINE (CHLORHYDRATE DE) équivalant à SERTRALINE 50 mg - ZOLOFT 50 mg',
                           'medicaments':[BRAND,COMBO]}])
        if '/v1/medicaments/' in url and url.endswith('/rcp'):
            if url.endswith('/'+CIS_BRAND+'/rcp') and self.brand_api_success: return Reply(DOC)
            return Reply(status=404)
        if 'base-donnees-publique.medicaments.gouv.fr/' in url:
            return Reply(HTML, is_html=True) if self.html_fallback else Reply(status=404)
        raise AssertionError('URL inattendue : '+url)

class Tests(unittest.TestCase):
    def test_sertraline_generic_field_denomination_substance(self):
        self.assertTrue(_first_party_match(GENERIC,'sertraline'))
    def test_brand_with_confirmed_active(self):
        self.assertTrue(_first_party_match(BRAND,'sertraline'))
    def test_reject_mixed_composition(self):
        self.assertFalse(_first_party_match(COMBO,'sertraline'))
    def test_reject_other_brands(self):
        self.assertFalse(_first_party_match({**BRAND,'composition':[{'substance':'FLUOXÉTINE'}]},'sertraline'))
    def test_salt_lookup_to_active(self):
        self.assertTrue(_first_party_match(BRAND,'sertraline hydrochloride'))
    def test_use_brand_when_generic_api_rcp_404(self):
        f=Fake(brand_api_success=True)
        d=find_rcp('sertraline',getter=f)
        self.assertEqual(d['document']['cis'],CIS_BRAND)
        self.assertTrue(any('/v1/generiques' in c[0] for c in f.calls))
    def test_source_official_fallback_404(self):
        f=Fake(html_fallback=True)
        d=find_rcp('sertraline',getter=f)
        self.assertEqual(d['document']['source'],'BDPM officielle · page HTML')
        self.assertIn('4.8',d['sections'])
    def test_html_stops_4_5_at_4_6(self):
        d=_official_sections(HTML)
        self.assertIn('Associations contre-indiquées : IMAO',d['4.5'])
        self.assertNotIn('présent paragraphe',d['4.5'])
    def test_html_does_not_include_notice_in_4_8(self):
        d=_official_sections(HTML)
        self.assertIn('Convulsions',d['4.8'])
        self.assertNotIn('Ne jamais inclure la notice',d['4.8'])
    def test_html_invalid_rejected(self):
        self.assertEqual(_official_sections('<html>aucun RCP disponible</html>'),{})
    def test_scenario_B_promoted_to_direct_sertraline(self):
        f=Fake(brand_api_success=True)
        res=compute(ScoreRequest(name='sertraline',scenario='B',reference_name='sertraline hydrochloride',
                                 reference_id='CHEMBL123',similarity_pct=95),getter=f)
        self.assertEqual(res['scenario_clinique'],'A')
        self.assertEqual(res['rcp']['cis'],CIS_BRAND)
    def test_missing_rcp_never_invents_score(self):
        f=Fake()
        res=compute(ScoreRequest(name='sertraline',scenario='A'),getter=f)
        self.assertIsNone(res.get('score_securite_100'))
        self.assertEqual(res['statut'],'source_indisponible')

if __name__=='__main__':unittest.main()
