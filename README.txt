MetaSafe — Correctif de récupération des RCP (16 novembre 2026)

PROBLÈME
La sertraline, dont la BDPM contient plusieurs spécialités (ex. ZOLOFT),
pouvait afficher "aucune correspondance" parce que :
- un champ de composition API (denominationSubstance) n'était pas lu ;
- les sels français/anglais et les noms commerciaux n'étaient pas reliés ;
- seuls quelques RCP via une API tierce étaient essayés ;
- le fallback vers la page officielle BDPM n'existait pas.

CE CORRECTIF
- détecte des mono-substances à partir de composition ou DCI précise ;
- recherche les groupes génériques et des spécialités de marque ;
- essaie plusieurs RCP vérifiés, avant la page officielle de la BDPM ;
- ne force jamais de score si le document ou les rubriques sont inexploitables ;
- préfère un RCP direct à l'estimation fondée sur un analogue ;
- conserve les sauvegardes, et ne remplace pas ADMET ni les métabolites.

INSTALLER (Mac, second terminal)
cd ~/Downloads/VIDAL_MetaSafe_V5_4
source .venv/bin/activate
unzip -o ~/Downloads/MetaSafe_Correctif_RCP_Sertraline.zip -d .
python installer_rcp_robuste.py
python -m unittest -v test_rcp_sertraline.py

Pour contrôler via l'API locale :
python - <<'PY'
import requests
r=requests.post('http://127.0.0.1:8000/api/pharma-safety/score-automatique-rcp',
                json={'name':'sertraline','scenario':'A'},timeout=130)
print('HTTP:',r.status_code)
d=r.json()
print('Statut:',d.get('statut'))
print('Spécialité:',(d.get('rcp') or {}).get('specialite'))
print('CIS:',(d.get('rcp') or {}).get('cis'))
print('Score:',d.get('score_securite_100'))
print('Couverture:',d.get('couverture_pct'))
print('Diagnostic:',d.get('diagnostic'))
PY

LIMITES
Les tests sont réalisés avec des réponses HTTP simulées. Le fonctionnement du
service tiers et du site officiel n'a pas été testé en direct sur le Mac utilisateur.
La conversion de la page HTML officielle reste conservative et peut échouer si la
BDPM change de structure ; ne jamais considérer une absence de rubrique comme
une absence de risque. L'évaluation est pédagogique et non clinique.
