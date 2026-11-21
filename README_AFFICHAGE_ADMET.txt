MetaSafe — Correctif d'affichage du rapport ADMET (16 novembre 2026)

PROBLEME VISE
L'ancien index.html attendait la réponse de Deep-PK (jusqu'à 60 secondes)
avant de rendre le rapport. Cela pouvait donner l'impression que les
prédictions ADMET-AI et les autres sections ne fonctionnaient plus.

MODIFICATION
- Le rapport /api/report et les résultats ADMET-AI s'affichent immédiatement
  après la réponse du serveur, sans attendre Deep-PK.
- Deep-PK est interrogé ensuite, avec un délai maximal de 60 secondes ; les
  comparaisons sont ajoutées uniquement quand les résultats sont disponibles.
- Le bouton de reprise de Deep-PK ne relance pas toute la recherche.
- Une nouvelle recherche annule l'ancienne requête Deep-PK.
- Les connecteurs de métabolites, CYPstrate et DDInter ne sont pas remplacés.
- Les erreurs d'affichage JavaScript sont signalées de façon plus claire.

INSTALLATION DANS LE 2e TERMINAL (racine du projet MetaSafe) :
cd ~/Downloads/VIDAL_MetaSafe_V5_4
cp public/index.html "public/index_avant_affichage_admet_$(date +%Y%m%d_%H%M%S).html"
unzip -o ~/Downloads/MetaSafe_Correctif_Affichage_ADMET.zip -d .

Puis actualiser le navigateur avec Cmd + Shift + R.
Si le serveur utilise uvicorn --reload, il n'est normalement pas necessaire
de l'arreter manuellement.

TEST : rechercher une molécule précédemment fonctionnelle, puis une qui
avait cessé d'afficher les résultats. Les sections ADMET-AI doivent devenir
visibles dès que /api/report répond, même si Deep-PK est lent.

SI LE SITE RESTE BLOQUE SUR « Identification de la molécule et calcul ADMET-AI »
Le problème survient avant l'affichage, côté /api/report ou serveur.
Lire le terminal Uvicorn et consulter la réponse JSON de /api/v5-status.
Ce correctif n'accélère pas le calcul Python des modèles.

VALIDATION : syntaxe JavaScript vérifiée avec node --check et contrôles
statiques du flux de rendu ; exécution de l'application complète sur Mac
non vérifiée.
- Les données ADMET-AI brutes restent consultables dans les rubriques
  Absorption, Distribution, Elimination et Toxicite, meme si Deep-PK ne repond pas.
