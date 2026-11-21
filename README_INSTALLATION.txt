INSTALLATION DE SyGMa — MetaSafe (Mac)

IMPORTANT : créer les sauvegardes automatiquement avant de modifier app.py et public/index.html.
SyGMa est une bibliothèque ancienne (2017), sous licence GPL. Python 3.12 : compatibilité non garantie.

1. Ouvrir le DEUXIEME Terminal et se placer dans MetaSafe :
   cd ~/Downloads/VIDAL_MetaSafe_V5_4
   source .venv/bin/activate

2. Télécharger ce ZIP dans ~/Downloads puis l'extraire :
   unzip -o ~/Downloads/MetaSafe_SyGMa_integration.zip -d .

3. Installer SyGMa dans le même environnement Python :
   python -m pip install 'SyGMa==1.1.0'

4. Vérifier sans modifier les autres modèles :
   python -m unittest -v test_sygma_connector.py
   python -c 'import sygma; from rdkit.Chem.inchi import INCHI_AVAILABLE; print("SyGMa disponible, InChI =",INCHI_AVAILABLE)'

5. Activer les routes et l'encart :
   python installer_sygma.py

6. Si ton site tourne déjà avec --reload, laisse le terminal serveur ouvert :
   Uvicorn recharge automatiquement app.py. Rafraîchir le navigateur avec Cmd+Shift+R.
   Si le serveur était arrêté, démarrer : python -m uvicorn app:app --reload

7. Rechercher une molécule puis onglet Métabolisme, encart SyGMa > Lancer SyGMa.

Cette version affiche les candidats SyGMa séparément et dédupliqués par SMILES canonique en interne.
La fusion tri-modèles BioTransformer/GLORYx/SyGMa nécessitera l'adaptation du module fusion_api.py, non fourni ici.

En cas d'échec d'import sur Mac Python 3.12, ne pas modifier RDKit à l'aveugle : fournir le message d'erreur.
Un échec SyGMa n'arrête pas MetaSafe.
Source : https://github.com/3D-e-Chem/sygma
