"""Démonstration strictement FICTIVE, aucune molécule réelle."""
import json
from scoring_securite_clinique import evaluer_securite_clinique

EXEMPLE = {
    'evenements_cliniques': {'source':'RCP FICTIF pour démonstration','preuve':'directe',
        'evenements':[{'terme':'Événement grave inventé','gravite':'grave','frequence':'rare'}]},
    'contre_indications_precautions': {'source':'RCP FICTIF 4.4','preuve':'directe',
        'signaux':['surveillance_clinique_renforcee']},
    'interactions_cliniques': {'source':'RCP FICTIF 4.5','preuve':'directe',
        'referentiel':'RCP','niveaux':['precaution_emploi']},
    'risque_cible_classe': {'source':'ÉTUDES FICTIVES','preuve':'classe_meme_mecanisme',
        'meme_cible_et_action':True,'niveau':'modere_documente'},
    'selectivite': {'source':'ESSAIS FICTIFS','preuve':'directe',
        'essais_comparables':True,'protéines_humaines':True,
        'nb_autres_cibles_testees':5,'ratio_selectivite':50},
    'toxicite_predite': {'source':'PRÉDICTIONS FICTIVES','preuve':'modele',
        'endpoints':[{'nom':'hERG','score':.7,'probabilite_evenement_adverse_verifiee':True},
                     {'nom':'Ames','score':.1,'probabilite_evenement_adverse_verifiee':True}]},
}
if __name__ == '__main__':
    print(json.dumps(evaluer_securite_clinique('A', EXEMPLE),ensure_ascii=False, indent=2))
