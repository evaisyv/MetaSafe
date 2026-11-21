MetaSafe — Refonte « laboratoire universitaire »
===============================================

Ce correctif modifie uniquement l'interface :
  - bandeau clair, typographie sobre, onglets compacts ;
  - suppression de la marque « × VIDAL » dans le titre ;
  - synthèse visible avant les onglets détaillés ;
  - suppression de l'onglet Pharmacovigilance ;
  - déplacement des alertes de cet ancien onglet vers Toxicité ;
  - conservation des mécanismes RCP, du score clinique et de ses sources.

ATTENTION : Il s'agit d'une refonte visuelle et de navigation.
Les nombres de la synthèse indiquent combien de résultats ont été reçus.
Ils ne sont PAS un score de sécurité, ni une preuve d'absence de risque.
Le calcul du score existant n'est pas modifié.

Installation sur Mac
--------------------
1. Quitter MetaSafe (Ctrl+C dans le terminal qui lance le serveur).
2. Décompresser ce ZIP dans le dossier du projet :
   ~/Downloads/VIDAL_MetaSafe_V5_4/
   Les quatre fichiers du ZIP doivent se retrouver à la racine du projet.

3. Dans Terminal, exécuter :

   cd ~/Downloads/VIDAL_MetaSafe_V5_4
   python3 installer_refonte_laboratoire.py
   python3 -m unittest -v test_refonte_laboratoire.py

4. Relancer MetaSafe comme d'habitude, puis forcer le rechargement
   du navigateur avec Cmd + Maj + R.

Sauvegarde et compatibilité
---------------------------
L'installateur vérifie les points de raccordement du fichier
public/index.html avant toute modification.

Avant installation, une sauvegarde de l'interface est créée dans
sauvegarde_avant_refonte_laboratoire_AAAAmmjj_.../public/index.html

Il est possible de relancer l'installateur : il n'ajoute rien en double.
Si la structure de l'interface a changé de façon incompatible, l'installation
s'interrompt sans toucher aux fichiers. Dans ce cas, fournir les fichiers
public/index.html et public/pharma_safety_ui.js actuels pour adapter le ZIP.

Aucun fichier Python du moteur, aucun endpoint, aucune donnée clinique
et aucun calcul de score ne sont modifiés.
