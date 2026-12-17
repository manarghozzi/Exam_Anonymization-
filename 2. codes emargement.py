
import os
import secrets
import string
from pathlib import Path

import segno
from openpyxl import load_workbook
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle


# ============================================================
# 1. CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent

ETUDIANTS_DIR = BASE_DIR / "etudiants"
SORTIE_DIR = BASE_DIR / "sortie"
PROFS_FILE = BASE_DIR / "profs.xlsx"
QR_DIR = SORTIE_DIR / "qr_temp"

SORTIE_DIR.mkdir(exist_ok=True)
QR_DIR.mkdir(exist_ok=True)

PAGE_WIDTH, PAGE_HEIGHT = A4

MARGE = 12 * mm
CARRE_SIZE = 8 * mm

NB_EMPLACEMENTS = 5

TAILLE_CASE = 23 * mm
HAUTEUR_ENTETE = 9 * mm

DEBUT_TABLEAU_Y = PAGE_HEIGHT - 63 * mm
BAS_TABLEAU_Y = 17 * mm


# ============================================================
# 2. UTILITAIRES
# ============================================================

def nettoyer(valeur):
    if valeur is None:
        return ""
    return str(valeur).strip()


def generer_identifiant(longueur=6):
    caracteres = string.ascii_uppercase + string.digits

    return "".join(
        secrets.choice(caracteres)
        for _ in range(longueur)
    )


# ============================================================
# 3. LECTURE DES ETUDIANTS
# ============================================================

def lire_classe(nom_fichier):

    wb = load_workbook(nom_fichier, data_only=True)
    ws = wb.active

    entetes = {}

    for col in range(1, ws.max_column + 1):

        valeur = nettoyer(
            ws.cell(1, col).value
        ).lower()

        if valeur:
            entetes[valeur] = col

    if "nom" not in entetes or "prenom" not in entetes:
        wb.close()

        raise ValueError(
            f"Les colonnes nom et prenom sont absentes "
            f"dans {nom_fichier.name}"
        )

    etudiants = []

    for row in range(2, ws.max_row + 1):

        nom = nettoyer(
            ws.cell(row, entetes["nom"]).value
        )

        prenom = nettoyer(
            ws.cell(row, entetes["prenom"]).value
        )

        if nom or prenom:

            etudiants.append({
                "nom": nom,
                "prenom": prenom
            })

    wb.close()

    return etudiants


# ============================================================
# 4. LECTURE DES PROFESSEURS
# ============================================================

def lire_professeurs():

    wb = load_workbook(PROFS_FILE, data_only=True)
    ws = wb.active

    entetes = {}

    for col in range(1, ws.max_column + 1):

        valeur = nettoyer(
            ws.cell(1, col).value
        ).lower()

        if valeur:
            entetes[valeur] = col

    for champ in ["prof", "matiere", "classe"]:

        if champ not in entetes:

            wb.close()

            raise ValueError(
                f"Colonne {champ} absente de profs.xlsx"
            )

    dernieres_valeurs = {
        "prof": "",
        "matiere": "",
        "classe": ""
    }

    donnees = []

    for row in range(2, ws.max_row + 1):

        ligne = {}

        for champ in ["prof", "matiere", "classe"]:

            valeur = nettoyer(
                ws.cell(row, entetes[champ]).value
            )

            if valeur:
                dernieres_valeurs[champ] = valeur

            ligne[champ] = dernieres_valeurs[champ]

        if not all(ligne.values()):
            continue

        classes = [
            element.strip()
            for element in ligne["classe"].replace(
                ";", ","
            ).split(",")
            if element.strip()
        ]

        for classe in classes:

            donnees.append({
                "prof": ligne["prof"],
                "matiere": ligne["matiere"],
                "classe": classe
            })

    wb.close()

    # Suppression des doublons

    resultat = []
    vus = set()

    for ligne in donnees:

        cle = (
            ligne["prof"],
            ligne["matiere"],
            ligne["classe"]
        )

        if cle not in vus:

            vus.add(cle)
            resultat.append(ligne)

    return resultat


# ============================================================
# 5. IDENTIFICATION DES FEUILLES
# ============================================================

def creer_identifiants(combinaisons):

    resultat = []
    ids_utilises = set()

    for combinaison in combinaisons:

        identifiant = generer_identifiant()

        while identifiant in ids_utilises:
            identifiant = generer_identifiant()

        ids_utilises.add(identifiant)

        # Contenu du QR principal

        contenu_qr = (
            f"{identifiant}/"
            f"{combinaison['prof']}/"
            f"{combinaison['matiere']}/"
            f"{combinaison['classe']}"
        )

        resultat.append({

            **combinaison,

            "id": identifiant,

            "payload": contenu_qr

        })

    return resultat


# ============================================================
# 6. GENERATION DES QR CODES
# ============================================================

def creer_qr(contenu, chemin, scale=8):

    qr = segno.make(contenu, error="M")

    qr.save(
        str(chemin),
        scale=scale,
        border=2,
        dark="black",
        light="white"
    )


# ============================================================
# 7. CARRES DE REDRESSAGE
# ============================================================

def dessiner_marqueurs(c):

    positions = [

        (MARGE, MARGE),

        (
            PAGE_WIDTH - MARGE - CARRE_SIZE,
            MARGE
        ),

        (
            MARGE,
            PAGE_HEIGHT - MARGE - CARRE_SIZE
        ),

        (
            PAGE_WIDTH - MARGE - CARRE_SIZE,
            PAGE_HEIGHT - MARGE - CARRE_SIZE
        )

    ]

    c.setFillColor(colors.black)

    for x, y in positions:

        c.rect(
            x,
            y,
            CARRE_SIZE,
            CARRE_SIZE,
            fill=1,
            stroke=0
        )


# ============================================================
# 8. ENTETE DE LA FEUILLE
# ============================================================

def dessiner_entete(c, code, numero_page, total_pages):

    dessiner_marqueurs(c)

    c.setFillColor(colors.black)

    c.setFont("Helvetica-Bold", 15)

    c.drawCentredString(
        PAGE_WIDTH / 2,
        PAGE_HEIGHT - 22 * mm,
        "FEUILLE D'EMARGEMENT"
    )

    c.setFont("Helvetica", 9)

    c.drawString(
        20 * mm,
        PAGE_HEIGHT - 32 * mm,
        f"Professeur : {code['prof']}"
    )

    c.drawString(
        20 * mm,
        PAGE_HEIGHT - 39 * mm,
        f"Matiere : {code['matiere']}"
    )

    c.drawString(
        20 * mm,
        PAGE_HEIGHT - 46 * mm,
        f"Classe : {code['classe']}"
    )

    # QR principal

    qr_path = QR_DIR / f"{code['id']}.png"

    qr_size = 27 * mm

    c.drawImage(
        str(qr_path),
        PAGE_WIDTH - 20 * mm - qr_size,
        PAGE_HEIGHT - 49 * mm,
        width=qr_size,
        height=qr_size,
        preserveAspectRatio=True,
        mask="auto"
    )

    c.setFont("Helvetica-Bold", 8)

    c.drawCentredString(
        PAGE_WIDTH - 20 * mm - qr_size / 2,
        PAGE_HEIGHT - 52 * mm,
        code["id"]
    )

    # Numero de page

    c.setFont("Helvetica", 7)

    c.drawCentredString(
        PAGE_WIDTH / 2,
        9 * mm,
        f"Page {numero_page}/{total_pages} - {code['id']}"
    )


# ============================================================
# 9. TABLEAU DES ETUDIANTS
# ============================================================

def creer_tableau(etudiants, premier_numero):

    largeur_nom = 45 * mm
    largeur_prenom = 32 * mm
    largeur_numero = 9 * mm

    largeur_disponible = PAGE_WIDTH - 2 * MARGE

    largeur_qr = (
        largeur_disponible
        - largeur_numero
        - largeur_nom
        - largeur_prenom
    ) / NB_EMPLACEMENTS

    donnees = [[
        "N°",
        "NOM",
        "PRENOM",
        "QR 1",
        "QR 2",
        "QR 3",
        "QR 4",
        "QR 5"
    ]]

    for index, etudiant in enumerate(
        etudiants,
        start=premier_numero
    ):

        donnees.append([

            str(index),

            etudiant["nom"],

            etudiant["prenom"],

            "", "", "", "", ""

        ])

    largeurs = [

        largeur_numero,
        largeur_nom,
        largeur_prenom

    ] + [largeur_qr] * NB_EMPLACEMENTS

    hauteurs = (
        [HAUTEUR_ENTETE]
        + [TAILLE_CASE] * len(etudiants)
    )

    tableau = Table(
        donnees,
        colWidths=largeurs,
        rowHeights=hauteurs
    )

    tableau.setStyle(TableStyle([

        (
            "BACKGROUND",
            (0, 0),
            (-1, 0),
            colors.HexColor("#D9E2F3")
        ),

        (
            "TEXTCOLOR",
            (0, 0),
            (-1, 0),
            colors.black
        ),

        (
            "FONTNAME",
            (0, 0),
            (-1, 0),
            "Helvetica-Bold"
        ),

        (
            "FONTNAME",
            (0, 1),
            (-1, -1),
            "Helvetica"
        ),

        (
            "FONTSIZE",
            (0, 0),
            (-1, -1),
            7
        ),

        (
            "ALIGN",
            (0, 0),
            (-1, -1),
            "CENTER"
        ),

        (
            "VALIGN",
            (0, 0),
            (-1, -1),
            "MIDDLE"
        ),

        (
            "GRID",
            (0, 0),
            (-1, -1),
            0.6,
            colors.black
        ),

        (
            "LEFTPADDING",
            (0, 0),
            (-1, -1),
            2
        ),

        (
            "RIGHTPADDING",
            (0, 0),
            (-1, -1),
            2
        )

    ]))

    return tableau


# ============================================================
# 10. PAGINATION AUTOMATIQUE
# ============================================================

def creer_feuilles_pdf(codes, classes):

    chemin_pdf = SORTIE_DIR / "feuilles_emargement.pdf"

    c = canvas.Canvas(
        str(chemin_pdf),
        pagesize=A4
    )

    hauteur_disponible = (
        DEBUT_TABLEAU_Y - BAS_TABLEAU_Y
    )

    nb_etudiants_par_page = int(

        (
            hauteur_disponible - HAUTEUR_ENTETE
        ) // TAILLE_CASE

    )

    if nb_etudiants_par_page < 1:

        raise ValueError(
            "La zone disponible est insuffisante."
        )

    total_pages_document = 0
    pages_par_code = {}

    # Calcul du nombre de pages par combinaison

    for code in codes:

        nb_etudiants = len(
            classes[code["classe"]]
        )

        nb_pages = max(

            1,

            (
                nb_etudiants
                + nb_etudiants_par_page
                - 1
            ) // nb_etudiants_par_page

        )

        pages_par_code[code["id"]] = nb_pages

        total_pages_document += nb_pages

    # Generation des pages

    for index_code, code in enumerate(
        codes,
        start=1
    ):

        etudiants = classes[code["classe"]]

        nb_pages = pages_par_code[code["id"]]

        # Decoupage automatique des étudiants

        morceaux = [

            etudiants[i:i + nb_etudiants_par_page]

            for i in range(
                0,
                len(etudiants),
                nb_etudiants_par_page
            )

        ]

        # Si aucun étudiant, créer quand même une page

        if not morceaux:
            morceaux = [[]]

        for page_locale, morceau in enumerate(
            morceaux,
            start=1
        ):

            # Entete repetee sur chaque page

            dessiner_entete(
                c,
                code,
                page_locale,
                nb_pages
            )

            premier_numero = (

                (page_locale - 1)
                * nb_etudiants_par_page
                + 1

            )

            tableau = creer_tableau(
                morceau,
                premier_numero
            )

            largeur, hauteur = tableau.wrap(

                PAGE_WIDTH - 2 * MARGE,

                hauteur_disponible

            )

            if hauteur > hauteur_disponible:

                raise ValueError(
                    "Le tableau depasse la zone imprimable."
                )

            tableau.drawOn(

                c,

                MARGE,

                DEBUT_TABLEAU_Y - hauteur

            )

            c.showPage()

        print(

            f"Combinaison {index_code}/{len(codes)} : "

            f"{code['prof']} - "

            f"{code['matiere']} - "

            f"{code['classe']} "

            f"({nb_pages} page(s))"

        )

    c.save()

    return chemin_pdf, total_pages_document


# ============================================================
# 11. PDF DES QR PRINCIPAUX
# ============================================================

def creer_pdf_qr(codes):

    chemin = SORTIE_DIR / "qr_feuilles_emargement.pdf"

    c = canvas.Canvas(
        str(chemin),
        pagesize=A4
    )

    x_depart = 20 * mm
    y_depart = PAGE_HEIGHT - 35 * mm

    x = x_depart
    y = y_depart

    taille = 32 * mm

    espace_x = 85 * mm
    espace_y = 75 * mm

    c.setFont("Helvetica-Bold", 13)

    c.drawString(
        20 * mm,
        PAGE_HEIGHT - 18 * mm,
        "QR CODES DES FEUILLES D'EMARGEMENT"
    )

    for index, code in enumerate(codes):

        qr_path = QR_DIR / f"{code['id']}.png"

        c.drawImage(
            str(qr_path),
            x,
            y - taille,
            width=taille,
            height=taille
        )

        c.setFont("Helvetica-Bold", 8)

        c.drawString(
            x,
            y - taille - 5 * mm,
            code["id"]
        )

        c.setFont("Helvetica", 7)

        c.drawString(
            x,
            y - taille - 10 * mm,
            code["prof"]
        )

        c.drawString(
            x,
            y - taille - 15 * mm,
            code["matiere"]
        )

        c.drawString(
            x,
            y - taille - 20 * mm,
            code["classe"]
        )

        if (index + 1) % 2 == 0:

            x = x_depart
            y -= espace_y

        else:

            x += espace_x

        # Nouvelle page si nécessaire

        if (
            y - taille < 20 * mm
            and index != len(codes) - 1
        ):

            c.showPage()

            c.setFont("Helvetica-Bold", 13)

            c.drawString(
                20 * mm,
                PAGE_HEIGHT - 18 * mm,
                "QR CODES DES FEUILLES D'EMARGEMENT (suite)"
            )

            y = PAGE_HEIGHT - 35 * mm
            x = x_depart

    c.save()

    return chemin


# ============================================================
# 12. PROGRAMME PRINCIPAL
# ============================================================

def main():

    print(
        "\n===== GENERATEUR DE FEUILLES D'EMARGEMENT =====\n"
    )

    if not PROFS_FILE.exists():

        raise FileNotFoundError(
            "Le fichier profs.xlsx est introuvable."
        )

    if not ETUDIANTS_DIR.exists():

        raise FileNotFoundError(
            "Le dossier etudiants est introuvable."
        )

    # ETAPE 1 : Lecture des fichiers

    print("[1/4] Lecture des fichiers Excel...")

    combinaisons = lire_professeurs()

    classes = {}

    for fichier in ETUDIANTS_DIR.glob("*.xlsx"):

        classes[fichier.stem] = lire_classe(fichier)

    if not combinaisons:

        raise ValueError(
            "Aucune combinaison professeur/matiere/classe trouvee."
        )

    # Verification des fichiers de classes

    for combinaison in combinaisons:

        classe = combinaison["classe"]

        if classe not in classes:

            raise FileNotFoundError(

                f"Fichier Excel manquant pour la classe {classe}. "

                f"Attendu : etudiants/{classe}.xlsx"

            )

    print(
        f"{len(combinaisons)} combinaison(s) trouvee(s)."
    )

    print(
        f"{len(classes)} classe(s) chargee(s)."
    )

    # ETAPE 2 : Generation des QR principaux

    print("[2/4] Creation des QR principaux...")

    codes = creer_identifiants(combinaisons)

    for code in codes:

        creer_qr(

            code["payload"],

            QR_DIR / f"{code['id']}.png"

        )

    # ETAPE 3 : Feuilles avec pagination

    print(
        "[3/4] Creation des feuilles avec pagination automatique..."
    )

    chemin_pdf, total_pages = creer_feuilles_pdf(
        codes,
        classes
    )

    # ETAPE 4 : PDF des QR

    print("[4/4] Creation du PDF des QR...")

    chemin_qr_pdf = creer_pdf_qr(codes)

    # RESULTAT

    print("\n===== TERMINE =====")

    print(f"Dossier de sortie : {SORTIE_DIR}")

    print("- feuilles_emargement.pdf")

    print("- qr_feuilles_emargement.pdf")

    print(
        f"Nombre total de pages : {total_pages}"
    )

    print(
        "\nAucun fichier de codes administrateur "
        "ou professeur n'est genere."
    )

    # Ouverture automatique du PDF

    try:

        os.startfile(str(chemin_pdf))

    except Exception:

        pass


if __name__ == "__main__":

    main()
