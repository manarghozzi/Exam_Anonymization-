# -*- coding: utf-8 -*-
"""Interface locale de regroupement et d'anonymisation des copies d'examen.

L'administrateur importe le PDF d'émargement et le PDF des copies.
Chaque QR de l'émargement est associé au nom placé sur la même ligne.
Chaque QR d'une feuille d'examen identifie UNE copie indépendante.
Les pages sans QR qui suivent un QR sont ajoutées à cette copie (mode recto-verso).
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import secrets
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

import cv2
import fitz
import numpy as np
import pandas as pd
import streamlit as st

try:
    import pytesseract
    from pytesseract import Output
except Exception:
    pytesseract = None
    Output = None

# Chemin habituel de Tesseract sous Windows (modifiable si installé ailleurs).
if pytesseract is not None:
    _tesseract_default = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    if _tesseract_default.exists():
        pytesseract.pytesseract.tesseract_cmd = str(_tesseract_default)


# ----------------------------- CONFIGURATION -----------------------------
APP_DIR = Path(__file__).resolve().parent
DB_PATH = APP_DIR / "examens_anonymes.db"
STORAGE = APP_DIR / "resultats_examens"
DPI = 300

st.set_page_config(page_title="Examens anonymes", page_icon="📄", layout="wide")


# -------------------------------- DATABASE -------------------------------
def db_connect():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def password_hash(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 250_000).hex()


def init_db():
    with db_connect() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            salt TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('admin','prof')),
            subjects TEXT NOT NULL DEFAULT '[]'
        );
        CREATE TABLE IF NOT EXISTS exams (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            subject TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS attendance (
            exam_id INTEGER NOT NULL,
            qr_code TEXT NOT NULL,
            student_name TEXT NOT NULL,
            PRIMARY KEY(exam_id, qr_code),
            FOREIGN KEY(exam_id) REFERENCES exams(id)
        );
        CREATE TABLE IF NOT EXISTS copies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            exam_id INTEGER NOT NULL,
            qr_code TEXT NOT NULL,
            anonymous_code TEXT NOT NULL,
            student_name TEXT NOT NULL,
            admin_pdf TEXT NOT NULL,
            professor_pdf TEXT NOT NULL,
            page_count INTEGER NOT NULL,
            grade REAL,
            grade_updated_at TEXT,
            created_at TEXT NOT NULL,
            UNIQUE(exam_id, qr_code),
            UNIQUE(exam_id, anonymous_code),
            FOREIGN KEY(exam_id) REFERENCES exams(id)
        );
        """)
        # Mise à niveau si la base existait déjà sans les colonnes de notes.
        columns = {row[1] for row in con.execute("PRAGMA table_info(copies)").fetchall()}
        if "grade" not in columns:
            con.execute("ALTER TABLE copies ADD COLUMN grade REAL")
        if "grade_updated_at" not in columns:
            con.execute("ALTER TABLE copies ADD COLUMN grade_updated_at TEXT")


def get_users_count() -> int:
    with db_connect() as con:
        return con.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def create_user(username: str, password: str, role: str, subjects=None):
    username = username.strip()
    if not username or not password:
        raise ValueError("Identifiant et mot de passe obligatoires.")
    salt = secrets.token_hex(16)
    with db_connect() as con:
        con.execute(
            "INSERT INTO users(username,salt,password_hash,role,subjects) VALUES(?,?,?,?,?)",
            (username, salt, password_hash(password, salt), role, json.dumps(subjects or [], ensure_ascii=False)),
        )


def authenticate(username: str, password: str):
    with db_connect() as con:
        user = con.execute("SELECT * FROM users WHERE username=?", (username.strip(),)).fetchone()
    if not user:
        return None
    if secrets.compare_digest(password_hash(password, user["salt"]), user["password_hash"]):
        result = dict(user)
        result["subjects"] = json.loads(result["subjects"] or "[]")
        return result
    return None


# ------------------------------ PDF / QR ---------------------------------
def pdf_to_images(pdf_bytes: bytes, dpi: int = DPI):
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    images = []
    scale = dpi / 72
    for page_index, page in enumerate(doc):
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        if pix.n == 4:
            arr = cv2.cvtColor(arr, cv2.COLOR_RGBA2RGB)
        elif pix.n == 3:
            arr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
        images.append((page_index, arr))
    doc.close()
    return images


def detect_qrs(image):
    """Retourne les QR décodés et leurs rectangles (x1,y1,x2,y2)."""
    detector = cv2.QRCodeDetector()
    found = []

    # Détection multiple (plusieurs QR peuvent être sur une ligne d'émargement).
    try:
        ok, decoded, points, _ = detector.detectAndDecodeMulti(image)
        if ok and points is not None:
            for value, quad in zip(decoded, points):
                value = str(value).strip()
                if value:
                    pts = np.asarray(quad).reshape(-1, 2)
                    x1, y1 = np.min(pts, axis=0)
                    x2, y2 = np.max(pts, axis=0)
                    found.append({"qr_code": value, "x1": int(x1), "y1": int(y1), "x2": int(x2), "y2": int(y2)})
    except Exception:
        pass

    # Repli pour une page contenant un seul QR, ou si la détection multiple échoue.
    if not found:
        try:
            value, points, _ = detector.detectAndDecode(image)
            if value and points is not None:
                pts = np.asarray(points).reshape(-1, 2)
                x1, y1 = np.min(pts, axis=0)
                x2, y2 = np.max(pts, axis=0)
                found.append({"qr_code": str(value).strip(), "x1": int(x1), "y1": int(y1), "x2": int(x2), "y2": int(y2)})
        except Exception:
            pass

    # Évite de retourner deux fois le même résultat.
    unique = {}
    for item in found:
        key = (item["qr_code"], item["x1"] // 8, item["y1"] // 8)
        unique[key] = item
    return list(unique.values())


def ocr_lines(image):
    """Lit les lignes de texte et leurs coordonnées. Retourne [] si OCR indisponible."""
    if pytesseract is None:
        return []
    rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    data = None
    for language in ("fra+eng", "fra", "eng"):
        try:
            data = pytesseract.image_to_data(
                rgb, lang=language, config="--psm 6", output_type=Output.DICT
            )
            break
        except Exception:
            continue
    if data is None:
        try:
            data = pytesseract.image_to_data(rgb, config="--psm 6", output_type=Output.DICT)
        except Exception:
            return []

    groups = {}
    count = len(data.get("text", []))
    for i in range(count):
        text = str(data["text"][i]).strip()
        try:
            conf = float(data["conf"][i])
        except Exception:
            conf = -1
        if not text or conf < 15:
            continue
        key = (data["page_num"][i], data["block_num"][i], data["par_num"][i], data["line_num"][i])
        x, y, w, h = (int(data[k][i]) for k in ("left", "top", "width", "height"))
        if key not in groups:
            groups[key] = {"words": [], "x1": x, "y1": y, "x2": x + w, "y2": y + h}
        groups[key]["words"].append(text)
        groups[key]["x1"] = min(groups[key]["x1"], x)
        groups[key]["y1"] = min(groups[key]["y1"], y)
        groups[key]["x2"] = max(groups[key]["x2"], x + w)
        groups[key]["y2"] = max(groups[key]["y2"], y + h)

    lines = []
    for group in groups.values():
        line_text = " ".join(group["words"]).strip()
        if line_text:
            group["text"] = line_text
            group["cy"] = (group["y1"] + group["y2"]) / 2
            lines.append(group)
    return lines


def guess_name_for_qr(qr, lines):
    """Associe un QR à la ligne OCR de même hauteur, en privilégiant le texte à droite."""
    if not lines:
        return ""
    qcy = (qr["y1"] + qr["y2"]) / 2
    qh = max(1, qr["y2"] - qr["y1"])
    max_distance = max(45, qh * 0.85)

    candidates = []
    for line in lines:
        dy = abs(line["cy"] - qcy)
        if dy > max_distance:
            continue
        # Le nom est normalement imprimé après le QR dans la même ligne.
        right_of_qr = line["x1"] >= qr["x2"] - 12
        candidates.append((0 if right_of_qr else 1, dy, line["text"]))
    if not candidates:
        return ""
    candidates.sort(key=lambda x: (x[0], x[1]))
    return candidates[0][2]


def read_attendance_pdf(pdf_bytes: bytes):
    rows = []
    errors = []
    for page_index, image in pdf_to_images(pdf_bytes):
        qrs = detect_qrs(image)
        lines = ocr_lines(image)
        if not qrs:
            errors.append(f"Page {page_index + 1} : aucun QR code détecté.")
        for qr in qrs:
            name = guess_name_for_qr(qr, lines)
            rows.append({
                "QR_code": qr["qr_code"],
                "Nom_etudiant": name,
                "Page_emargement": page_index + 1,
            })
    # Un même QR détecté deux fois sur le document n'est conservé qu'une fois.
    df = pd.DataFrame(rows, columns=["QR_code", "Nom_etudiant", "Page_emargement"])
    if not df.empty:
        df = df.drop_duplicates(subset=["QR_code"], keep="first").reset_index(drop=True)
    return df, errors


def safe_name(value: str) -> str:
    value = re.sub(r"[^\w.-]+", "_", str(value).strip(), flags=re.UNICODE)
    value = value.strip("._")
    return value[:80] or "Etudiant_sans_nom"


def make_pdf_from_pages(source_doc, page_indices, destination: Path):
    out = fitz.open()
    for index in page_indices:
        out.insert_pdf(source_doc, from_page=index, to_page=index)
    destination.parent.mkdir(parents=True, exist_ok=True)
    out.save(destination)
    out.close()


def process_copies_pdf(pdf_bytes: bytes, exam_id: int, exam_name: str, mapping: dict, duplex: bool):
    """Une page portant un QR commence UNE copie. Les pages sans QR suivantes
    sont ajoutées à la copie en cours seulement si le mode recto-verso est activé."""
    source = fitz.open(stream=pdf_bytes, filetype="pdf")
    page_qrs = []
    for page_index, page in enumerate(source):
        pix = page.get_pixmap(matrix=fitz.Matrix(DPI / 72, DPI / 72), alpha=False)
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
        if pix.n == 3:
            arr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
        elif pix.n == 4:
            arr = cv2.cvtColor(arr, cv2.COLOR_RGBA2RGB)
        qrs = detect_qrs(arr)
        page_qrs.append(qrs)

    groups = []
    current = None
    unassigned_pages = []
    multiple_qr_pages = []
    for page_index, qrs in enumerate(page_qrs):
        if len(qrs) > 1:
            multiple_qr_pages.append(page_index + 1)
            unassigned_pages.append(page_index + 1)
            continue
        if len(qrs) == 1:
            if current is not None:
                groups.append(current)
            current = {"qr_code": qrs[0]["qr_code"], "pages": [page_index]}
        else:
            if current is not None and duplex:
                current["pages"].append(page_index)
            else:
                unassigned_pages.append(page_index + 1)
    if current is not None:
        groups.append(current)

    output_exam = STORAGE / str(exam_id)
    admin_root = output_exam / "administrateur"
    prof_root = output_exam / "professeur_anonyme"
    results = []
    problems = []

    # Numérotation anonyme qui continue si l'administrateur relance un import.
    with db_connect() as con:
        existing = con.execute("SELECT COUNT(*) FROM copies WHERE exam_id=?", (exam_id,)).fetchone()[0]

    used_qrs = set()
    anon_number = existing + 1
    for group in groups:
        qr = group["qr_code"]
        if qr in used_qrs:
            problems.append(f"QR {qr} apparaît sur plusieurs débuts de copie : copie ignorée pour éviter un doublon.")
            continue
        used_qrs.add(qr)
        student = mapping.get(qr)
        if not student:
            problems.append(f"QR {qr} (pages {','.join(str(p+1) for p in group['pages'])}) absent de l'émargement ou sans nom : non attribué.")
            continue

        # Ne pas recréer silencieusement une copie déjà importée.
        with db_connect() as con:
            duplicate = con.execute("SELECT 1 FROM copies WHERE exam_id=? AND qr_code=?", (exam_id, qr)).fetchone()
        if duplicate:
            problems.append(f"QR {qr} déjà importé : ignoré.")
            continue

        anon_code = f"AN{anon_number:04d}"
        anon_number += 1
        student_folder = admin_root / safe_name(student)
        admin_pdf = student_folder / f"{anon_code}.pdf"
        prof_pdf = prof_root / f"{anon_code}.pdf"
        make_pdf_from_pages(source, group["pages"], admin_pdf)
        make_pdf_from_pages(source, group["pages"], prof_pdf)

        with db_connect() as con:
            con.execute(
                "INSERT INTO copies(exam_id,qr_code,anonymous_code,student_name,admin_pdf,professor_pdf,page_count,created_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (exam_id, qr, anon_code, student, str(admin_pdf), str(prof_pdf), len(group["pages"]), datetime.now().isoformat(timespec="seconds")),
            )
        results.append({
            "Étudiant": student,
            "Code_anonyme": anon_code,
            "QR_code": qr,
            "Nombre_de_pages": len(group["pages"]),
        })

    source.close()
    if unassigned_pages:
        problems.append("Pages sans QR non rattachées : " + ", ".join(map(str, unassigned_pages)) + ".")
    if multiple_qr_pages:
        problems.append("Plusieurs QR détectés sur les pages : " + ", ".join(map(str, multiple_qr_pages)) + ". Vérifier ces pages.")
    return pd.DataFrame(results), problems


def get_exams():
    with db_connect() as con:
        return con.execute("SELECT * FROM exams ORDER BY id DESC").fetchall()


def get_exam(exam_id):
    with db_connect() as con:
        return con.execute("SELECT * FROM exams WHERE id=?", (exam_id,)).fetchone()


def get_copies(exam_id):
    with db_connect() as con:
        return con.execute("SELECT * FROM copies WHERE exam_id=? ORDER BY anonymous_code", (exam_id,)).fetchall()


def zip_admin_folder(exam_id):
    root = STORAGE / str(exam_id) / "administrateur"
    memory = io.BytesIO()
    with zipfile.ZipFile(memory, "w", zipfile.ZIP_DEFLATED) as zf:
        if root.exists():
            for path in root.rglob("*.pdf"):
                zf.write(path, path.relative_to(root))
    memory.seek(0)
    return memory.getvalue()


# --------------------------------- PAGES ----------------------------------
def login_page():
    st.title("Gestion des examens anonymes")
    if get_users_count() == 0:
        st.subheader("Première utilisation — créer le compte administrateur")
        with st.form("first_admin"):
            username = st.text_input("Identifiant administrateur", value="admin")
            password = st.text_input("Mot de passe", type="password")
            confirm = st.text_input("Confirmer le mot de passe", type="password")
            submitted = st.form_submit_button("Créer le compte")
        if submitted:
            if len(password) < 8:
                st.error("Choisis un mot de passe d'au moins 8 caractères.")
            elif password != confirm:
                st.error("Les deux mots de passe ne correspondent pas.")
            else:
                create_user(username, password, "admin")
                st.success("Compte administrateur créé. Connecte-toi.")
                st.rerun()
        return

    with st.form("login"):
        st.subheader("Connexion")
        username = st.text_input("Identifiant")
        password = st.text_input("Mot de passe", type="password")
        submitted = st.form_submit_button("Se connecter", use_container_width=True)
    if submitted:
        user = authenticate(username, password)
        if user:
            st.session_state["user"] = user
            st.rerun()
        else:
            st.error("Identifiant ou mot de passe incorrect.")


def admin_page(user):
    st.title("Espace administrateur")
    tabs = st.tabs(["Traitement des scans", "Copies et résultats", "Comptes professeurs"])

    with tabs[0]:
        st.subheader("1. Créer ou sélectionner l'examen")
        with st.form("create_exam"):
            exam_name = st.text_input("Nom de l'examen", placeholder="Ex. Examen final — janvier")
            subject = st.text_input("Matière", placeholder="Ex. Électronique")
            create_exam_btn = st.form_submit_button("Créer l'examen")
        if create_exam_btn:
            if not exam_name.strip() or not subject.strip():
                st.error("Le nom de l'examen et la matière sont obligatoires.")
            else:
                with db_connect() as con:
                    con.execute("INSERT INTO exams(name,subject,created_at) VALUES(?,?,?)",
                                (exam_name.strip(), subject.strip(), datetime.now().isoformat(timespec="seconds")))
                st.success("Examen créé.")
                st.rerun()

        exams = get_exams()
        if not exams:
            st.info("Crée d'abord un examen.")
        else:
            exam_labels = {f"{e['name']} — {e['subject']} (#{e['id']})": e["id"] for e in exams}
            chosen_label = st.selectbox("Examen à traiter", list(exam_labels.keys()))
            exam_id = exam_labels[chosen_label]
            exam = get_exam(exam_id)
            st.divider()
            st.subheader("2. Lire la feuille d'émargement")
            attendance_file = st.file_uploader("Importer le PDF scanné de la feuille d'émargement", type=["pdf"], key=f"attendance_{exam_id}")
            if st.button("Analyser les QR codes et les noms", disabled=attendance_file is None, key=f"read_att_{exam_id}"):
                with st.spinner("Lecture des QR codes et reconnaissance des noms..."):
                    df, errors = read_attendance_pdf(attendance_file.getvalue())
                st.session_state[f"attendance_df_{exam_id}"] = df
                st.session_state[f"attendance_errors_{exam_id}"] = errors

            state_key = f"attendance_df_{exam_id}"
            if state_key in st.session_state:
                current_df = st.session_state[state_key]
                errors = st.session_state.get(f"attendance_errors_{exam_id}", [])
                if errors:
                    for msg in errors:
                        st.warning(msg)
                if current_df.empty:
                    st.error("Aucun QR code n'a été lu. Vérifie la qualité du scan et la lisibilité des QR codes.")
                else:
                    st.caption("Vérifie et corrige les noms reconnus avant de valider. Toutes les copies portant les QR codes d'une même ligne seront rangées dans le dossier de cet étudiant.")
                    edited = st.data_editor(
                        current_df,
                        use_container_width=True,
                        hide_index=True,
                        num_rows="dynamic",
                        column_config={
                            "QR_code": st.column_config.TextColumn("QR code", disabled=True),
                            "Nom_etudiant": st.column_config.TextColumn("Nom de l'étudiant", required=True),
                            "Page_emargement": st.column_config.NumberColumn("Page", disabled=True),
                        },
                        key=f"attendance_editor_{exam_id}",
                    )
                    copies_file = st.file_uploader("Importer le PDF de toutes les copies scannées", type=["pdf"], key=f"copies_{exam_id}")
                    duplex = st.checkbox("Scan recto-verso : rattacher les pages sans QR à la copie précédente (ordre du PDF : recto, verso, recto, verso...)", value=True, key=f"duplex_{exam_id}")
                    if st.button("Valider l'émargement et traiter les copies", type="primary", disabled=copies_file is None, key=f"process_{exam_id}"):
                        clean = edited.copy()
                        clean["QR_code"] = clean["QR_code"].astype(str).str.strip()
                        clean["Nom_etudiant"] = clean["Nom_etudiant"].astype(str).str.strip()
                        clean = clean[(clean["QR_code"] != "") & (clean["Nom_etudiant"] != "")]
                        if clean.empty:
                            st.error("Aucune association QR / étudiant valide.")
                        elif clean["QR_code"].duplicated().any():
                            st.error("Un QR code apparaît plusieurs fois dans le tableau. Chaque QR doit être unique.")
                        else:
                            mapping = dict(zip(clean["QR_code"], clean["Nom_etudiant"]))
                            with db_connect() as con:
                                con.execute("DELETE FROM attendance WHERE exam_id=?", (exam_id,))
                                con.executemany(
                                    "INSERT INTO attendance(exam_id,qr_code,student_name) VALUES(?,?,?)",
                                    [(exam_id, qr, name) for qr, name in mapping.items()],
                                )
                            with st.spinner("Lecture des copies, association et création des dossiers..."):
                                result_df, problems = process_copies_pdf(copies_file.getvalue(), exam_id, exam["name"], mapping, duplex)
                            st.session_state[f"last_result_{exam_id}"] = result_df
                            st.session_state[f"last_problems_{exam_id}"] = problems
                            st.rerun()

            result_key = f"last_result_{exam_id}"
            if result_key in st.session_state:
                st.divider()
                st.subheader("Résultat du dernier traitement")
                result_df = st.session_state[result_key]
                if result_df.empty:
                    st.warning("Aucune copie n'a été créée. Consulte les problèmes ci-dessous.")
                else:
                    st.success(f"{len(result_df)} copie(s) individuelle(s) créée(s).")
                    st.dataframe(result_df, use_container_width=True, hide_index=True)
                for problem in st.session_state.get(f"last_problems_{exam_id}", []):
                    st.warning(problem)

    with tabs[1]:
        st.subheader("Toutes les copies — vue administrateur")
        exams = get_exams()
        if not exams:
            st.info("Aucun examen enregistré.")
        else:
            labels = {f"{e['name']} — {e['subject']} (#{e['id']})": e["id"] for e in exams}
            label = st.selectbox("Choisir un examen", list(labels.keys()), key="admin_view_exam")
            exam_id = labels[label]
            copies = get_copies(exam_id)
            if not copies:
                st.info("Aucune copie traitée pour cet examen.")
            else:
                data = [{"Étudiant": c["student_name"], "Code anonyme": c["anonymous_code"], "QR code": c["qr_code"], "Pages": c["page_count"], "Note /20": c["grade"]} for c in copies]
                st.dataframe(pd.DataFrame(data), use_container_width=True, hide_index=True)
                st.download_button(
                    "Télécharger les dossiers étudiants (ZIP)",
                    data=zip_admin_folder(exam_id),
                    file_name=f"{safe_name(get_exam(exam_id)['name'])}_dossiers_etudiants.zip",
                    mime="application/zip",
                )
                st.caption("Le ZIP contient un dossier par étudiant, avec un PDF indépendant pour chaque QR code.")
                st.markdown("**Ouvrir une copie :**")
                for c in copies:
                    with open(c["admin_pdf"], "rb") as f:
                        pdf_bytes = f.read()
                    st.download_button(
                        f"{c['student_name']} — {c['anonymous_code']}.pdf",
                        data=pdf_bytes,
                        file_name=f"{c['anonymous_code']}.pdf",
                        mime="application/pdf",
                        key=f"admin_download_{c['id']}",
                    )

    with tabs[2]:
        st.subheader("Créer un compte professeur")
        st.caption("Un professeur ne voit que les examens dont la matière lui est attribuée.")
        with st.form("new_prof"):
            username = st.text_input("Identifiant du professeur")
            password = st.text_input("Mot de passe", type="password")
            subjects_text = st.text_input("Matière(s) autorisée(s), séparées par des virgules", placeholder="Électronique, Automatique")
            submitted = st.form_submit_button("Créer le compte professeur")
        if submitted:
            subjects = [s.strip() for s in subjects_text.split(",") if s.strip()]
            try:
                if not subjects:
                    raise ValueError("Indique au moins une matière.")
                if len(password) < 8:
                    raise ValueError("Le mot de passe doit contenir au moins 8 caractères.")
                create_user(username, password, "prof", subjects)
                st.success("Compte professeur créé.")
            except sqlite3.IntegrityError:
                st.error("Cet identifiant existe déjà.")
            except ValueError as exc:
                st.error(str(exc))

        with db_connect() as con:
            profs = con.execute("SELECT username,subjects FROM users WHERE role='prof' ORDER BY username").fetchall()
        if profs:
            st.markdown("**Comptes professeurs existants**")
            st.dataframe(pd.DataFrame([{"Identifiant": p["username"], "Matières autorisées": ", ".join(json.loads(p["subjects"] or "[]"))} for p in profs]), use_container_width=True, hide_index=True)


def professor_page(user):
    st.title("Espace professeur — correction anonyme")
    authorized_subjects = set(user.get("subjects", []))
    exams = [e for e in get_exams() if e["subject"] in authorized_subjects]
    if not exams:
        st.info("Aucun examen n'est actuellement attribué à ton compte.")
        return
    labels = {f"{e['name']} — {e['subject']}": e["id"] for e in exams}
    label = st.selectbox("Choisir un examen", list(labels.keys()))
    exam_id = labels[label]
    copies = get_copies(exam_id)
    if not copies:
        st.info("Aucune copie disponible.")
        return
    st.write(f"**{len(copies)} copie(s) à consulter**")
    for c in copies:
        # Aucune identité ni QR n'est affiché dans l'espace professeur.
        with st.container(border=True):
            left, right = st.columns([3, 1])
            with left:
                st.subheader(c["anonymous_code"])
                st.caption(f"{c['page_count']} page(s)")
                st.caption("Note enregistrée : " + (f"{c['grade']}/20" if c["grade"] is not None else "pas encore notée"))
            with right:
                prof_path = Path(c["professor_pdf"])
                if prof_path.exists():
                    st.download_button(
                        "Télécharger la copie PDF",
                        data=prof_path.read_bytes(),
                        file_name=f"{c['anonymous_code']}.pdf",
                        mime="application/pdf",
                        key=f"prof_download_{c['id']}",
                        use_container_width=True,
                    )
                else:
                    st.error("PDF indisponible")
            with st.form(f"grade_form_{c['id']}"):
                current_grade = float(c["grade"]) if c["grade"] is not None else 0.0
                grade = st.number_input(
                    "Note sur 20", min_value=0.0, max_value=20.0, value=current_grade, step=0.25,
                    key=f"grade_input_{c['id']}"
                )
                save_grade = st.form_submit_button("Enregistrer la note")
            if save_grade:
                with db_connect() as con:
                    con.execute(
                        "UPDATE copies SET grade=?, grade_updated_at=? WHERE id=? AND exam_id=?",
                        (float(grade), datetime.now().isoformat(timespec="seconds"), c["id"], exam_id),
                    )
                st.success(f"Note de {c['anonymous_code']} enregistrée.")
                st.rerun()


def main():
    init_db()
    STORAGE.mkdir(parents=True, exist_ok=True)
    if "user" not in st.session_state:
        login_page()
        return

    user = st.session_state["user"]
    with st.sidebar:
        st.write(f"Connecté : **{user['username']}**")
        st.write("Rôle : Administrateur" if user["role"] == "admin" else "Rôle : Professeur")
        if st.button("Se déconnecter", use_container_width=True):
            del st.session_state["user"]
            st.rerun()

    if user["role"] == "admin":
        admin_page(user)
    else:
        professor_page(user)


if __name__ == "__main__":
    main()
