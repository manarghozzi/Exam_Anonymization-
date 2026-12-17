"""
Génère des QR codes (ID aléatoire de 12 caractères, correction Q, version 1)
et les place dans un PDF, à taille physique exacte.

- 10 IDs uniques, chacun imprimé 2 fois = 20 QR au total
- Module = 0,8 mm, marge blanche = 4 modules  ->  QR de 23,2 mm (~2,3 cm)
- Sorties : qr_codes.pdf (à imprimer) et ids.csv (table des IDs)

Installation :  pip install segno reportlab
"""
import csv
import secrets
import string

import segno
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

# ---------------- Paramètres ----------------
NB_IDS = 10            # nombre d'IDs uniques
COPIES = 2             # chaque ID est imprimé 2 fois
LONGUEUR_ID = 12       # 12 caractères aléatoires
ERREUR = "q"           # niveau de correction Q
MODULE_MM = 0.8        # taille d'un petit carré en mm
BORDURE = 4            # marge blanche (en modules)
SORTIE_PDF = "qr_codes.pdf"
SORTIE_CSV = "ids.csv"

# Majuscules + chiffres => mode alphanumérique (le plus compact)
ALPHABET = string.ascii_uppercase + string.digits


def generer_ids(n, longueur):
    """Génère n IDs aléatoires uniques (module secrets = aléatoire sûr)."""
    ids = set()
    while len(ids) < n:
        ids.add("".join(secrets.choice(ALPHABET) for _ in range(longueur)))
    return sorted(ids)


def creer_qr(identifiant):
    """Crée le QR et vérifie que c'est bien la version 1 (21x21)."""
    qr = segno.make(identifiant, error=ERREUR, micro=False, boost_error=False)
    assert qr.version == 1, f"Version {qr.version} au lieu de 1 : taille différente"
    return qr


def dessiner_qr(c, qr, x, y):
    """Dessine le QR en vectoriel. (x, y) = coin bas-gauche, marge comprise."""
    m = MODULE_MM * mm
    nb = len(qr.matrix)
    total = (nb + 2 * BORDURE) * m

    # fond blanc (la zone de silence)
    c.setFillColorRGB(1, 1, 1)
    c.rect(x, y, total, total, stroke=0, fill=1)

    # modules noirs
    c.setFillColorRGB(0, 0, 0)
    for r, ligne in enumerate(qr.matrix):
        for col, val in enumerate(ligne):
            if val:
                px = x + (BORDURE + col) * m
                py = y + total - (BORDURE + r + 1) * m
                # léger débordement (0.01 mm) pour éviter les fines lignes blanches
                c.rect(px, py, m + 0.01, m + 0.01, stroke=0, fill=1)
    return total


def main():
    ids = generer_ids(NB_IDS, LONGUEUR_ID)
    # chaque ID est répété COPIES fois, les copies sont côte à côte
    liste = [i for i in ids for _ in range(COPIES)]

    qr_test = creer_qr(ids[0])
    taille = (len(qr_test.matrix) + 2 * BORDURE) * MODULE_MM  # en mm

    # Mise en page A4
    largeur, hauteur = A4
    espace_x = 8 * mm
    espace_y = 12 * mm            # place pour le texte sous le QR
    cell_w = taille * mm + espace_x
    cell_h = taille * mm + espace_y
    colonnes = 4                  # 2 IDs x 2 copies par ligne
    marge_x = (largeur - colonnes * cell_w + espace_x) / 2
    marge_haut = 20 * mm

    c = canvas.Canvas(SORTIE_PDF, pagesize=A4)
    c.setTitle("QR codes")
    lignes_par_page = int((hauteur - 2 * marge_haut) // cell_h)
    par_page = colonnes * lignes_par_page

    for k, identifiant in enumerate(liste):
        if k > 0 and k % par_page == 0:
            c.showPage()
        pos = k % par_page
        r, col = divmod(pos, colonnes)
        x = marge_x + col * cell_w
        y = hauteur - marge_haut - (r + 1) * cell_h + espace_y

        dessiner_qr(c, creer_qr(identifiant), x, y)

        # ID en clair sous le QR (solution de secours)
        c.setFillColorRGB(0, 0, 0)
        c.setFont("Courier", 8)
        c.drawCentredString(x + taille * mm / 2, y - 4 * mm, identifiant)

    c.save()

    with open(SORTIE_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "copies"])
        for i in ids:
            w.writerow([i, COPIES])

    print(f"{len(liste)} QR générés ({len(ids)} IDs x {COPIES} copies)")
    print(f"Taille de chaque QR : {taille:.1f} mm (marge comprise)")
    print(f"PDF : {SORTIE_PDF}  |  Table : {SORTIE_CSV}")

    # --- Téléchargement automatique si vous êtes sur Google Colab ---
    try:
        from google.colab import files  # type: ignore
        files.download(SORTIE_PDF)
    except ImportError:
        pass


if __name__ == "__main__":
    main()