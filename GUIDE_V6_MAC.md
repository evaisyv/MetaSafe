# Guide très simple — Installer V6 sur ton Mac sans perdre MetaSafe

**Le ZIP téléchargé doit être décompressé dans Téléchargements et le dossier doit s'appeler `MetaSafe_V6_stable`.**

1. Ferme le serveur actuel dans Terminal avec **Control + C**.
2. Ouvre **Terminal** et copie les commandes ci-dessous une à une :

```bash
cd ~/Downloads/VIDAL_MetaSafe_V5_4
source .venv/bin/activate
python ~/Downloads/MetaSafe_V6_stable/installer_v6.py . --dry-run
```

La première commande du script affiche seulement la liste des fichiers qui changeraient. Si c'est bien ton dossier MetaSafe actuel, exécute ensuite :

```bash
python ~/Downloads/MetaSafe_V6_stable/installer_v6.py .
python outils/diagnostic_v6.py
```

Le script conserve ton environnement Python, tes modèles, tes calculs Deep-PK/GLORYx et les réglages du fichier `.env`. Les anciens fichiers de code modifiés sont sauvegardés dans le dossier de MetaSafe.

3. Lance le site :

```bash
python -m uvicorn app:app --reload
```

4. Dans Safari ou Chrome, ouvre **http://127.0.0.1:8000**.

5. Pour ajouter l'index officiel des médicaments français, **arrête temporairement le site** avec Control + C, puis copie :

```bash
python outils/charger_bdpm.py --telecharger
```

Cela télécharge uniquement les fichiers publics des **spécialités** et de leur **composition**. Si ce téléchargement ne marche pas, ouvre https://base-donnees-publique.medicaments.gouv.fr/telechargement, télécharge les deux fichiers, puis lance :

```bash
python outils/charger_bdpm.py --cis ~/Downloads/CIS_bdpm.txt --compo ~/Downloads/CIS_COMPO_bdpm.txt
```

Tu peux relancer le serveur. Les RCP eux-mêmes seront toujours récupérés séparément (leur disponibilité dépend encore du service distant).

## Si une source échoue

Arrête le serveur, puis tape :

```bash
python outils/diagnostic_v6.py --reseau
```

Envoie le résultat du diagnostic ; **ne joins pas ton vrai fichier `.env`**.

## Si la V6 rencontre un problème

Dans le dossier `VIDAL_MetaSafe_V5_4`, cherche `sauvegarde_code_avant_v6_...` : il contient une copie des anciens fichiers de code remplacés. Aucun modèle ni donnée ne sont supprimés par la mise à jour.

**Important :** le simulateur d'ordonnance reste pédagogique et partiel. Ne l'utilise pas pour prendre une décision médicale réelle.
