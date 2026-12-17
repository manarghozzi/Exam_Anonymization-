"""
Feuilles de réponse (copies d'examen) recto-verso, à imprimer.

RECTO : 4 carrés de repérage, titre, zone pour coller le QR code de l'étudiant, lignes d'écriture
VERSO : 4 carrés de repérage, les MÊMES lignes aux mêmes positions que le recto

Les 4 carrés (8 mm, à 12 mm des bords) sont placés comme sur la feuille d'émargement :
le même programme de redressage fonctionne pour les deux types de feuilles.

LANCER :   python copies_anonymes.py            (1 copie recto-verso)
           python copies_anonymes.py 50         (50 copies)
Installation (une seule fois) :   python -m pip install reportlab
"""
import os
import sys

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

# ==========================================
# PARAMETRES (en mm, origine = coin bas-gauche de la feuille)
# ==========================================
NOMBRE_COPIES = 1
NOM_PDF = "copies_anonymes.pdf"

LARGEUR, HAUTEUR = A4

# Carrés de repérage
TAILLE_CARRE = 8 * mm
MARGE_CARRE = 12 * mm

# Textes de l'en-tête (modifiables)
TITRE = "FEUILLE DE RÉPONSE"
CONSIGNE = "Copie anonyme : n'écrivez ni votre nom ni votre prénom sur cette feuille."

# Zone pour le QR autocollant (recto seulement) : en haut à droite, À CÔTÉ du carré, jamais dessus
QR_TAILLE = 30 * mm
ECART_CARRE_QR = 8 * mm                                    # espace libre entre le carré et la zone QR
QR_X = LARGEUR - MARGE_CARRE - TAILLE_CARRE - ECART_CARRE_QR - QR_TAILLE
QR_Y = HAUTEUR - MARGE_CARRE - QR_TAILLE                   # haut de la zone aligné sur le haut du carré

# Lignes d'écriture : identiques recto et verso
X_DEBUT = 25 * mm
X_FIN = LARGEUR - 25 * mm
Y_DEBUT = 244 * mm
Y_FIN = 25 * mm
ESPACEMENT = 8 * mm

X_TEXTE = MARGE_CARRE + TAILLE_CARRE + 8 * mm              # les textes commencent après le carré
GRIS_GUIDE = 0.65                                          # gris clair : disparaît au scan


# ==========================================
# CONTROLE DE LA MISE EN PAGE
# ==========================================
def carres_positions():
    return [
        (MARGE_CARRE, MARGE_CARRE),
        (LARGEUR - MARGE_CARRE - TAILLE_CARRE, MARGE_CARRE),
        (MARGE_CARRE, HAUTEUR - MARGE_CARRE - TAILLE_CARRE),
        (LARGEUR - MARGE_CARRE - TAILLE_CARRE, HAUTEUR - MARGE_CARRE - TAILLE_CARRE),
    ]


def ecart(r1, r2):
    """Distance entre deux rectangles (x, y, largeur, hauteur) ; 0 s'ils se touchent ou se chevauchent."""
    dx = max(r1[0] - (r2[0] + r2[2]), r2[0] - (r1[0] + r1[2]), 0)
    dy = max(r1[1] - (r2[1] + r2[3]), r2[1] - (r1[1] + r1[3]), 0)
    return (dx ** 2 + dy ** 2) ** 0.5


def verifier_mise_en_page():
    """Arrête le programme si un élément touche un carré de repérage (protège contre une erreur de réglage)."""
    zone_qr = (QR_X, QR_Y, QR_TAILLE, QR_TAILLE)
    zone_lignes = (X_DEBUT, Y_FIN, X_FIN - X_DEBUT, Y_DEBUT - Y_FIN)
    en_tete = (X_TEXTE, 252 * mm, QR_X - X_TEXTE - 4 * mm, 33 * mm)         # titre, consigne, champs
    for i, (x, y) in enumerate(carres_positions(), start=1):
        carre = (x, y, TAILLE_CARRE, TAILLE_CARRE)
        for nom, zone in (("la zone QR", zone_qr), ("les lignes d'écriture", zone_lignes), ("l'en-tête", en_tete)):
            if ecart(carre, zone) < 5 * mm:
                raise SystemExit(f"Réglage incorrect : {nom} est à moins de 5 mm du carré de repérage n°{i}.")
    for gauche, droite in ((en_tete, zone_qr), (zone_qr, zone_lignes)):
        if ecart(gauche, droite) < 3 * mm:
            raise SystemExit("Réglage incorrect : l'en-tête, la zone QR et les lignes se touchent.")


# ==========================================
# ELEMENTS COMMUNS
# ==========================================
def dessiner_carres(c):
    c.setFillColorRGB(0, 0, 0)
    for x, y in carres_positions():
        c.rect(x, y, TAILLE_CARRE, TAILLE_CARRE, fill=1, stroke=0)


def dessiner_lignes(c):
    c.setStrokeColorRGB(GRIS_GUIDE, GRIS_GUIDE, GRIS_GUIDE)
    c.setLineWidth(0.4)
    y = Y_DEBUT
    while y >= Y_FIN - 0.01:
        c.line(X_DEBUT, y, X_FIN, y)
        y -= ESPACEMENT


def dessiner_pied(c, texte):
    c.setFillColorRGB(0.45, 0.45, 0.45)
    c.setFont("Helvetica", 7)
    c.drawCentredString(LARGEUR / 2, 14 * mm, texte)


# ==========================================
# RECTO
# ==========================================
def dessiner_zone_qr(c):
    """Quatre repères d'angle (pas de cadre fermé : un autocollant un peu plus petit ne laisse rien dépasser)."""
    c.setStrokeColorRGB(0.45, 0.45, 0.45)
    c.setLineWidth(0.8)
    b = 5 * mm
    x0, y0, x1, y1 = QR_X, QR_Y, QR_X + QR_TAILLE, QR_Y + QR_TAILLE
    for (cx, cy, sx, sy) in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)):
        c.line(cx, cy, cx + sx * b, cy)
        c.line(cx, cy, cx, cy + sy * b)
    c.setFillColorRGB(0.45, 0.45, 0.45)
    c.setFont("Helvetica", 6.5)
    c.drawCentredString(QR_X + QR_TAILLE / 2, QR_Y + QR_TAILLE / 2 + 1.5 * mm, "COLLER LE")
    c.drawCentredString(QR_X + QR_TAILLE / 2, QR_Y + QR_TAILLE / 2 - 1.5 * mm, "QR CODE ICI")


def dessiner_champ(c, etiquette, x, y, longueur):
    c.setFillColorRGB(0, 0, 0)
    c.setFont("Helvetica", 9)
    c.drawString(x, y, etiquette)
    debut = x + c.stringWidth(etiquette, "Helvetica", 9) + 2 * mm
    c.setStrokeColorRGB(0.4, 0.4, 0.4)
    c.setLineWidth(0.4)
    c.line(debut, y - 0.8 * mm, debut + longueur, y - 0.8 * mm)
    return debut + longueur


def dessiner_recto(c):
    dessiner_carres(c)

    c.setFillColorRGB(0, 0, 0)
    c.setFont("Helvetica-Bold", 17)
    c.drawString(X_TEXTE, 276 * mm, TITRE)

    c.setFillColorRGB(0.35, 0.35, 0.35)
    c.setFont("Helvetica-Oblique", 7.5)
    c.drawString(X_TEXTE, 269.5 * mm, CONSIGNE)

    fin = dessiner_champ(c, "Matière :", X_TEXTE, 261 * mm, 32 * mm)
    dessiner_champ(c, "Date :", fin + 5 * mm, 261 * mm, 24 * mm)

    dessiner_zone_qr(c)

    # filet qui sépare l'en-tête de la zone d'écriture
    c.setStrokeColorRGB(0.4, 0.4, 0.4)
    c.setLineWidth(0.6)
    c.line(X_DEBUT, 250 * mm, X_FIN, 250 * mm)

    dessiner_lignes(c)
    dessiner_pied(c, "Recto  -  la suite est au verso")
    c.showPage()


# ==========================================
# VERSO : mêmes carrés, mêmes lignes, mêmes positions
# ==========================================
def dessiner_verso(c):
    dessiner_carres(c)
    c.setFillColorRGB(0.45, 0.45, 0.45)
    c.setFont("Helvetica-Bold", 9)
    c.drawString(X_TEXTE, 276 * mm, "VERSO")
    dessiner_lignes(c)
    dessiner_pied(c, "Verso")
    c.showPage()


# ==========================================
# GENERATION DU PDF
# ==========================================
def generer_pdf(nombre_copies):
    verifier_mise_en_page()
    dossier = os.path.dirname(os.path.abspath(__file__))
    chemin_pdf = os.path.join(dossier, NOM_PDF)

    c = canvas.Canvas(chemin_pdf, pagesize=A4)
    c.setTitle("Feuilles de réponse")
    for _ in range(nombre_copies):
        dessiner_recto(c)
        dessiner_verso(c)
    c.save()

    print("PDF généré avec succès !")
    print("Fichier :", chemin_pdf)
    print("Nombre de copies :", nombre_copies)
    print("Nombre total de pages :", nombre_copies * 2)
    return chemin_pdf


if __name__ == "__main__":
    copies = NOMBRE_COPIES
    if len(sys.argv) > 1:
        try:
            copies = int(sys.argv[1])
            assert copies >= 1
        except (ValueError, AssertionError):
            raise SystemExit("Donnez un nombre de copies entier, par exemple :  python copies_anonymes.py 50")
    chemin = generer_pdf(copies)
    if hasattr(os, "startfile"):                 # Windows : ouvre le PDF directement
        try:
            os.startfile(chemin)
        except OSError:
            pass