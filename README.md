
# Examens anonymes par QR code

Système de numérisation du passage, de la correction et de la publication des notes d'examens papier, avec anonymat des copies, basé sur des QR codes.

## Principe
1. Génération des QR étudiants (2 exemplaires identiques par feuille).
2. Génération des feuilles d'émargement (QR principal + 4 carrés de redressage + 5 cases QR par étudiant).
3. Impression de copies anonymes recto-verso avec zone pour coller le QR.
4. Examen : l'étudiant colle un QR sur sa copie et le second sur sa ligne d'émargement.
5. Scan des émargements et des copies.
6. Interface Streamlit : association QR / nom, création d'un PDF par copie, code anonyme, correction par le professeur, publication des notes.

## Installation
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Utilisation
```powershell
python 1_generer_qr_etudiants.py
python 2_feuilles_emargement.py     # nécessite profs.xlsx et le dossier etudiants/
python 3_copies_anonymes.py 50      # 50 copies recto-verso
streamlit run 4_app_streamlit.py
```

### Format des fichiers Excel
- `profs.xlsx` : colonnes `prof`, `matiere`, `classe`.
- `etudiants/<classe>.xlsx` : colonnes `nom`, `prenom`. Le nom du fichier doit être identique à la classe indiquée dans `profs.xlsx`.
Voir le dossier `exemples/`.

- Le redressage par les 4 carrés n'est pas encore implémenté dans l'interface.
- Le QR principal de l'émargement n'est pas encore décodé automatiquement.
- Le module de correction QCM est séparé.

## Confidentialité
Ne jamais publier `profs.xlsx`, le dossier `etudiants/`, la base `.db` ni les PDF générés.
