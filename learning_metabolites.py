"""Experimental metabolite detection classifier.

The target is detection under ONE specified assay context; it is not formation
probability in human patients, and it does not estimate fraction of dose.
"""
from __future__ import annotations
from pathlib import Path
import io, json
import pandas as pd
import numpy as np
from joblib import dump, load
from rdkit import Chem, DataStructs
from rdkit.Chem import rdFingerprintGenerator, rdMolDescriptors
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import roc_auc_score, brier_score_loss
from chemistry import canonical, molecule

GEN = rdFingerprintGenerator.GetMorganGenerator(radius=2,fpSize=256)
SCHEMA='metasafe-detection-v1'

def fingerprint(smiles):
    a=np.zeros(256,dtype=np.float32)
    DataStructs.ConvertToNumpyArray(GEN.GetFingerprint(molecule(smiles)),a)
    return a

def features(parent, metabolite):
    fp1=fingerprint(parent);fp2=fingerprint(metabolite)
    p=molecule(parent);m=molecule(metabolite)
    extras=np.array([(rdMolDescriptors.CalcExactMolWt(m)-rdMolDescriptors.CalcExactMolWt(p))/200,
                     (m.GetNumHeavyAtoms()-p.GetNumHeavyAtoms())/20],dtype=np.float32)
    return np.concatenate((fp1,fp2,np.abs(fp1-fp2),extras))

def scaffold(smiles):
    from rdkit.Chem.Scaffolds import MurckoScaffold
    mol=molecule(smiles)
    return MurckoScaffold.MurckoScaffoldSmiles(mol=mol) or canonical(smiles)

def train_csv(raw:bytes, destination: str):
    if len(raw)>8_000_000: raise ValueError('Le CSV dépasse 8 Mo.')
    df=pd.read_csv(io.BytesIO(raw))
    required={'substrate_smiles','metabolite_smiles','detected','assay_context'}
    if not required.issubset(df.columns):
        raise ValueError('Colonnes nécessaires : substrate_smiles, metabolite_smiles, detected, assay_context.')
    if len(df)>30_000:raise ValueError('30 000 lignes maximum par import.')
    contexts=[str(c).strip() for c in df.assay_context.dropna().unique()]
    if len(contexts)!=1 or not contexts[0]:
        raise ValueError('Un seul contexte expérimental homogène doit être présent par modèle.')
    context=contexts[0][:180]
    rows=[]
    for row in df.itertuples(index=False):
        try:
            a=canonical(str(row.substrate_smiles));b=canonical(str(row.metabolite_smiles))
            val=str(row.detected).strip().lower()
            if val not in ('0','1','0.0','1.0'):continue
            rows.append((a,b,int(float(val))))
        except (ValueError,TypeError):continue
    if len(rows)<120:raise ValueError('Au moins 120 paires expérimentales valides sont nécessaires.')
    # Strictly require tested negatives and deduplicate independent pairs.
    unique={}
    for a,b,y in rows:
        if (a,b) in unique and unique[(a,b)]!=y:
            raise ValueError('Étiquettes contradictoires sur une même paire : nettoyer les expériences.')
        unique[(a,b)]=y
    rows=[(a,b,y) for (a,b),y in unique.items()]
    y=np.array([r[2] for r in rows],dtype=int)
    if len(rows)<120 or (y==1).sum()<35 or (y==0).sum()<35:
        raise ValueError('Après déduplication : au moins 120 paires, 35 détectées et 35 non détectées réellement testées.')
    groups=[scaffold(a) for a,_,_ in rows]
    if len(set(groups))<25:
        raise ValueError('Minimum 25 familles structurales distinctes nécessaires pour tester la généralisation.')
    X=np.vstack([features(a,b) for a,b,_ in rows]); groups=np.array(groups)
    indices=np.arange(len(rows))
    trtemp,test=next(GroupShuffleSplit(test_size=.20,random_state=17).split(X,y,groups))
    train,cal_rel=next(GroupShuffleSplit(test_size=.25,random_state=31).split(X[trtemp],y[trtemp],groups[trtemp]))
    tr=trtemp[train];cal=trtemp[cal_rel]
    for ix in [tr,cal,test]:
        if len(ix)<15 or len(set(y[ix]))!=2:raise ValueError('Partitions train/cal/test déséquilibrées : données supplémentaires nécessaires.')
    model=RandomForestClassifier(n_estimators=160,min_samples_leaf=3,n_jobs=-1,random_state=42,class_weight='balanced_subsample')
    model.fit(X[tr],y[tr]);calp=model.predict_proba(X[cal])[:,1]
    calibrator=LogisticRegression().fit(calp.reshape(-1,1),y[cal])
    testp=calibrator.predict_proba(model.predict_proba(X[test])[:,1].reshape(-1,1))[:,1]
    auc=float(roc_auc_score(y[test],testp));brier=float(brier_score_loss(y[test],testp))
    usable=bool(auc>=0.65 and brier<=0.25 and min((y[test]==0).sum(),(y[test]==1).sum())>=8)
    bundle={'schema':SCHEMA,'model':model,'calibrator':calibrator,
            'assay_context':context,'auc':round(auc,3),'brier':round(brier,3),
            'n_total':len(rows),'n_train':len(tr),'n_calibration':len(cal),'n_test':len(test),
            'usable':usable,
            'limitation':'P(détection) dans ce protocole uniquement ; ni P(formation in vivo) ni rendement. La validation par scaffold ne garantit pas les molécules très nouvelles.'}
    Path(destination).parent.mkdir(parents=True,exist_ok=True)
    dump(bundle,destination,compress=3)
    return {key:value for key,value in bundle.items() if key not in ('model','calibrator')}

def load_model(path):
    file=Path(path)
    if not file.is_file():return None
    try:
        data=load(file)
        if data.get('schema')!=SCHEMA:return None
        return data
    except Exception:return None

def predict(bundle,parent,metabolite):
    if not bundle or not bundle.get('usable'):return None
    X=features(parent,metabolite).reshape(1,-1)
    raw=bundle['model'].predict_proba(X)[:,1].reshape(-1,1)
    return round(float(bundle['calibrator'].predict_proba(raw)[0,1]),3)
