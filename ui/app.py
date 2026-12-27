"""Interface web : connexion, validation des reponses, historique, tableau de bord."""

import base64
import json
import os
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from email.utils import parseaddr
from html import escape
from pathlib import Path

import httpx
import pandas as pd
import streamlit as st

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000/api/v1")
# Adresse vue par le navigateur (API_URL est l'adresse interne a Docker).
GOOGLE_LOGIN_URL = os.environ.get("PUBLIC_API_URL", "http://127.0.0.1:8000/api/v1") + "/auth/google/login"
STATUS = {
    "pending": "En attente",
    "accepted": "Envoi en cours",
    "edited": "Modifiée, envoi en cours",
    "sent": "Envoyée",
    "rejected": "Refusée",
    "ignored": "Sans réponse nécessaire",
}

CATEGORY = {
    "demande_devis": "Demande de devis",
    "stage_pfe": "Stage PFE",
    "correction_cv": "Correction de CV",
    "rendu_travail": "Rendu de travail",
    "rattrapage": "Rattrapage",
    "examen": "Examen",
    "support_cours": "Supports de cours",
    "reclamation": "Réclamation",
    "remerciement": "Remerciement",
    "rendez_vous": "Rendez-vous",
    "demande_info": "Demande d'information",
    "notification_auto": "Notification automatique",
    "autre": "Autre",
}
CHANNEL = {"gmail": "Gmail", "telegram": "Telegram"}

HERE = Path(__file__).parent
MONTHS = ("janv.", "févr.", "mars", "avr.", "mai", "juin",
          "juil.", "août", "sept.", "oct.", "nov.", "déc.")
MAX_FILE = 5 * 1024 * 1024

st.set_page_config(page_title="Assistant de réponses", page_icon=str(HERE / "static/logo.svg"),
                   layout="wide")


# La session de Streamlit est perdue a chaque actualisation : le jeton (valable 30 minutes,
# verifie par l'API) est aussi garde dans un cookie du navigateur.
COOKIE = "assistant_session"
TOKEN_SHAPE = re.compile(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")


def write_cookie(token: str) -> None:
    """Enregistre le jeton, ou efface le cookie avec un jeton vide."""
    if token and not TOKEN_SHAPE.fullmatch(token):
        return
    age = 1800 if token else 0
    st.html(f'<script>document.cookie = "{COOKIE}={token}; Max-Age={age}; Path=/; SameSite=Strict";</script>',
            unsafe_allow_javascript=True)


def restore_session() -> None:
    saved = str(st.context.cookies.get(COOKIE) or "")
    # st.context garde les cookies du chargement : apres une deconnexion, on les ignore.
    if "token" not in st.session_state and not st.session_state.get("signed_out") \
            and TOKEN_SHAPE.fullmatch(saved):
        st.session_state.token = saved


def sign_out() -> None:
    st.session_state.clear()
    st.session_state.signed_out = True


def call(method: str, path: str, **kwargs):
    headers = {}
    if "token" in st.session_state:
        headers["Authorization"] = f"Bearer {st.session_state.token}"
    kwargs.setdefault("timeout", 15)
    try:
        response = httpx.request(method, API_URL + path, headers=headers, **kwargs)
    except httpx.HTTPError:
        st.error("Le serveur est injoignable.")
        st.stop()
    if response.status_code == 401 and "token" in st.session_state:
        sign_out()
        st.rerun()
    return response


def error_message(response) -> str:
    try:
        return response.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return f"Erreur {response.status_code}"


def css(name: str) -> None:
    st.html(f"<style>{(HERE / name).read_text(encoding='utf-8')}</style>")


# Tout texte recu passe par escape() avant d'entrer dans du HTML.
def logo(channel: str) -> str:
    if channel not in CHANNEL:
        return "<span></span>"
    return f'<img src="app/static/{channel}.svg" alt="{CHANNEL[channel]}">'


def when(value: str) -> str:
    date = datetime.fromisoformat(value)
    return f"{date.day} {MONTHS[date.month - 1]} à {date:%H:%M}"


def person(sender: str) -> tuple[str, str]:
    if "@" not in sender:
        return sender, ""
    name, address = parseaddr(sender)
    return name or address or sender, address


def tags(item: dict, with_status: bool = False) -> str:
    parts = []
    if with_status:
        status = item["status"] if item["status"] in STATUS else "pending"
        parts.append(f'<span class="state {status}">{STATUS[status]}</span>')
    parts.append(f'<span class="tag">{CATEGORY.get(item["category"], "Autre")}</span>')
    if item["urgency"] == "high":
        parts.append('<span class="hot">Urgent</span>')
    count = len(item.get("attachments") or [])
    if count:
        parts.append(f"<span>{count} fichier{'s' if count > 1 else ''}</span>")
    return f'<div class="tags">{"".join(parts)}</div>'


def empty(title: str, text: str) -> None:
    st.html(f'<div class="empty"><b>{title}</b><span>{text}</span></div>')


def lead(text: str) -> None:
    st.html(f'<p class="lead">{text}</p>')


def login_page() -> None:
    css("login.css")
    with st.container(key="login"):
        board, access = st.columns([1.25, 1])
        with board, st.container(key="board"):
            st.html(
                '<div class="brand"><img src="app/static/logo.svg" alt="">Assistant de réponses</div>'
                '<div class="pitch">On vous écrit.<br>Vous relisez, puis vous envoyez.</div>'
                '<div class="channels"><img src="app/static/gmail.svg" alt="">'
                '<img src="app/static/telegram.svg" alt="">'
                '<span>Vos messageries réunies au même endroit</span></div>'
                '<div class="question"><b>Un client, sur Telegram</b>'
                "Bonjour, pouvez-vous m'envoyer un devis pour ces modifications&nbsp;?</div>"
                '<div class="sheet"><div class="copy">Bonjour,\n'
                "Oui, bien sûr. Je vous prépare le devis et je reviens vers vous.\n"
                "Bien cordialement</div>"
                '<img src="app/static/tick.svg" alt=""></div>'
            )
        with access, st.container(key="access"):
            st.title("Connexion", anchor=False)
            lead("Accès réservé aux comptes autorisés.")
            # st.link_button ouvre un nouvel onglet : un lien simple reste dans le meme.
            st.html(f'<a class="google" href="{escape(GOOGLE_LOGIN_URL)}">'
                    '<img src="app/static/google.svg" alt="">Continuer avec Google</a>')
            st.html('<div class="or">ou avec un mot de passe</div>')
            with st.form("login-form"):
                email = st.text_input("Adresse e-mail")
                password = st.text_input("Mot de passe", type="password")
                if st.form_submit_button("Se connecter", type="primary", width="stretch"):
                    response = call("POST", "/auth/token", json={"email": email, "password": password})
                    if response.status_code == 200:
                        st.session_state.token = response.json()["access_token"]
                        st.rerun()
                    st.error(error_message(response))


def show_attachment(item: dict, index: int, name: str) -> None:
    key = f"file-{item['id']}-{index}"
    with st.container(horizontal=True, vertical_alignment="center"):
        st.text(name)
        if key not in st.session_state:
            if not st.button("Ouvrir", key=f"open-{key}", icon=":material/visibility:"):
                return
            path = (f"/channels/accounts/{item['account_id']}/messages/"
                    f"{item['external_id']}/attachments/{index}")
            response = call("GET", path, timeout=60)
            if response.status_code != 200:
                st.error(error_message(response))
                return
            st.session_state[key] = response.content
        content = st.session_state[key]
        st.download_button("Télécharger", content, file_name=name, key=f"dl-{key}",
                           icon=":material/download:")
    if content.startswith(b"%PDF"):
        st.pdf(content, height=500, key=f"pdf-{key}")
    elif name.lower().endswith((".png", ".jpg", ".jpeg")):
        st.image(content)


def show_message(item: dict, with_status: bool = False) -> None:
    name, address = person(item["sender"])
    extra = f"<span>{escape(address)}</span>" if address and address != name else ""
    st.html(
        f"<h2>{escape(item['subject'] or 'Sans objet')}</h2>"
        f'<div class="who">{logo(item["channel"])}<b>{escape(name)}</b>{extra}'
        f"<span>{when(item['created_at'])}</span></div>{tags(item, with_status)}"
    )
    if item["suspicious"]:
        st.warning("Message suspect : il contient peut-être des consignes piégées.")
    elif item["uncertain"]:
        st.info("Tri incertain : relisez attentivement.")
    st.html(f'<div class="letter">{escape(item["body"])}</div>')
    if item.get("attachments"):
        st.html('<div class="label">Fichiers reçus</div>')
        for index, filename in enumerate(item["attachments"]):
            show_attachment(item, index, filename)
        source = CHANNEL.get(item["channel"], "la messagerie")
        st.caption(f"Lus dans {source} à votre demande, jamais enregistrés ni donnés à l'IA.")


def message_list(items: list[dict], state: str, with_status: bool = False) -> dict:
    """Liste cliquable ; renvoie le message ouvert."""
    ids = [i["id"] for i in items]
    if st.session_state.get(state) not in ids:
        st.session_state[state] = ids[0]
    for item in items:
        name = person(item["sender"])[0]
        with st.container(key=f"row-{item['id']}"):
            st.html(
                f'<div class="mail">{logo(item["channel"])}<b>{escape(name)}</b>'
                f"<time>{when(item['created_at'])}</time>"
                f'<div class="subject">{escape(item["subject"] or "Sans objet")}</div>'
                f"{tags(item, with_status)}</div>"
            )
            # Bouton transparent pose sur la ligne ; son libelle sert aux lecteurs d'ecran.
            safe = re.sub(r"[^\w\s@.-]", "", name).replace("_", " ")
            if st.button(f"Ouvrir le message de {safe}", key=f"pick-{state}-{item['id']}",
                         type="primary" if st.session_state[state] == item["id"] else "secondary"):
                st.session_state[state] = item["id"]
                st.rerun()
    return next(i for i in items if i["id"] == st.session_state[state])


def decide(item_id: str, action: str, message: str, **kwargs) -> None:
    response = call("POST", f"/suggestions/{item_id}/{action}", **kwargs)
    if response.status_code == 200:
        st.session_state.flash = message
        st.rerun()
    st.error(error_message(response))


def quote_settings() -> dict | None:
    response = call("GET", "/suggestions/quote-settings")
    if response.status_code != 200:
        st.error(error_message(response))
        return None
    return response.json()


def price_table(rows: list[dict], key: str, with_quantity: bool) -> list[dict]:
    """Tableau modifiable ; renvoie les lignes completes."""
    columns = ["Prestation", "Prix (DH)"] + (["Quantité"] if with_quantity else [])
    frame = pd.DataFrame(rows, columns=columns).astype({c: "float" for c in columns[1:]})
    config = {"Prestation": st.column_config.TextColumn(width="medium", max_chars=120)}
    for column in columns[1:]:
        config[column] = st.column_config.NumberColumn(min_value=0, step=1, width="small")
    edited = st.data_editor(frame, key=key, column_config=config, num_rows="dynamic",
                            hide_index=True, width="stretch")
    return [row for row in edited.to_dict("records")
            if isinstance(row["Prestation"], str) and row["Prestation"].strip()
            and pd.notna(row["Prix (DH)"])]


def find_requests(key: str, message: str, services: list[str]) -> None:
    with st.spinner("L'assistant lit le message..."):
        response = call("POST", "/ai/quote-lines", timeout=180,
                        json={"message": message[:10000], "services": services})
    if response.status_code != 200:
        st.error(error_message(response))
        return
    round_number = st.session_state.get(f"q-found-{key}", {}).get("round", 0) + 1
    st.session_state[f"q-found-{key}"] = {"round": round_number, "requests": response.json()}


def quote_builder(key: str, client: str, message: str = "") -> None:
    """Choix des prestations puis PDF ; le resultat reste dans la session sous quote-<key>."""
    settings = quote_settings()
    if settings is None:
        return
    if not settings["name"]:
        st.info("Renseignez d'abord votre nom et vos tarifs dans la page « Devis ».")
        return
    name = st.text_input("Client", client, key=f"q-client-{key}", max_chars=100)
    details = st.text_input("Adresse ou ICE du client (facultatif)", key=f"q-details-{key}", max_chars=200)
    services = [i["label"] for i in settings["items"]]
    if message and services and st.button("Repérer les demandes du message", key=f"q-find-{key}",
                                          icon=":material/checklist:"):
        find_requests(key, message, services)
    found = st.session_state.get(f"q-found-{key}", {"round": 0, "requests": []})
    quantities = Counter()
    for request in found["requests"]:
        index = request["service"]
        if index is not None and index < len(services):
            quantities[index] += request["quantity"]
    if found["round"]:
        if not found["requests"]:
            st.info("Aucune demande repérée : remplissez les quantités vous-même.")
        for request in found["requests"]:
            index = request["service"]
            known = index is not None and index < len(services)
            st.text(f"« {request['excerpt']} » : "
                    + (services[index] if known else "hors grille, à chiffrer à la main"))
        if found["requests"]:
            st.caption("Proposition de l'IA : vérifiez chaque ligne avant de créer le devis.")
    st.caption("Mettez une quantité sur les prestations voulues. Vous pouvez ajouter une ligne.")
    rows = [{"Prestation": i["label"], "Prix (DH)": float(i["price"]), "Quantité": quantities[n]}
            for n, i in enumerate(settings["items"])]
    lines = [
        {"label": r["Prestation"].strip(), "price": round(float(r["Prix (DH)"]), 2),
         "quantity": round(float(r["Quantité"]), 2)}
        for r in price_table(rows, f"q-lines-{key}-{found['round']}", True)
        if pd.notna(r["Quantité"]) and r["Quantité"] > 0
    ]
    net = sum(line["price"] * line["quantity"] for line in lines)
    total = net * (1 + float(settings["vat_rate"]) / 100)
    if lines:
        st.text(f"Total à payer : {total:,.2f} DH".replace(",", " ").replace(".", ","))
    if st.button("Créer le devis", key=f"q-make-{key}", icon=":material/receipt_long:",
                 disabled=not lines or not name.strip()):
        response = call("POST", "/suggestions/quotes", timeout=30,
                        json={"client_name": name.strip(), "client_details": details, "lines": lines})
        if response.status_code != 200:
            st.error(error_message(response))
            return
        number = response.headers.get("X-Quote-Number", "devis")
        st.session_state[f"quote-{key}"] = (f"{number}.pdf", response.content)
        st.rerun()


def quote_preview(key: str) -> None:
    filename, content = st.session_state[f"quote-{key}"]
    with st.container(horizontal=True, vertical_alignment="center"):
        st.download_button("Télécharger", content, file_name=filename, key=f"q-dl-{key}",
                           icon=":material/download:")
        if st.button("Retirer", key=f"q-drop-{key}"):
            del st.session_state[f"quote-{key}"]
            st.rerun()
    st.pdf(content, height=500, key=f"q-pdf-{key}")


def quote_page() -> None:
    st.title("Devis", anchor=False)
    lead("Les montants sont calculés par l'application à partir de vos tarifs, jamais par l'IA.")
    view = st.segmented_control("Affichage", ["Nouveau devis", "Mes informations et tarifs"],
                                default="Nouveau devis", required=True, label_visibility="collapsed")
    if view != "Mes informations et tarifs":
        quote_builder("new", "")
        if "quote-new" in st.session_state:
            st.html('<div class="label">Votre devis</div>')
            quote_preview("new")
        return
    quote_settings_form()


def quote_settings_form() -> None:
    """Informations du vendeur et grille : affichees dans Devis et dans le profil Telegram."""
    settings = quote_settings()
    if settings is None:
        return
    with st.form("quote-settings", border=False):
        left, right = st.columns(2)
        data = {
            "name": left.text_input("Nom ou raison sociale", settings["name"], max_chars=100),
            "address": right.text_input("Adresse", settings["address"], max_chars=200),
            "phone": left.text_input("Téléphone", settings["phone"], max_chars=40),
            "email": right.text_input("E-mail", settings["email"], max_chars=100),
            "ice": left.text_input("ICE", settings["ice"], max_chars=30),
            "tax_id": right.text_input("Identifiant fiscal (IF)", settings["tax_id"], max_chars=30),
            "trade_register": left.text_input("Registre de commerce (RC)", settings["trade_register"], max_chars=30),
            "business_tax": right.text_input("Taxe professionnelle (TP)", settings["business_tax"], max_chars=30),
        }
        one, two, three = st.columns(3)
        data["vat_rate"] = one.number_input("TVA (%)", 0.0, 30.0, float(settings["vat_rate"]), step=1.0)
        data["deposit_rate"] = two.number_input("Acompte (%)", 0.0, 100.0, float(settings["deposit_rate"]), step=5.0)
        data["validity_days"] = three.number_input("Validité (jours)", 1, 365, int(settings["validity_days"]))
        data["terms"] = st.text_area("Conditions écrites sur le devis", settings["terms"], max_chars=600)
        st.html('<div class="label">Grille tarifaire</div>')
        rows = [{"Prestation": i["label"], "Prix (DH)": float(i["price"])} for i in settings["items"]]
        items = price_table(rows, "grid", False)
        if st.form_submit_button("Enregistrer", type="primary"):
            data["items"] = [{"label": r["Prestation"].strip(), "price": round(float(r["Prix (DH)"]), 2)}
                             for r in items]
            saved = call("PUT", "/suggestions/quote-settings", json=data)
            if saved.status_code == 200:
                st.success("Informations enregistrées.")
            else:
                st.error(error_message(saved))


def reply_form(item: dict) -> None:
    proposed = item["proposed_reply"] or ""
    st.html('<div class="label">Votre réponse</div>')
    if not proposed:
        st.info("Aucune réponse n'a pu être proposée : écrivez la vôtre.")
    text = st.text_area("Votre réponse", proposed, height=280, max_chars=5000,
                        key=f"reply-{item['id']}", label_visibility="collapsed")
    key = item["id"]
    with st.expander("Préparer un devis", icon=":material/receipt_long:"):
        quote_builder(key, person(item["sender"])[0], f"{item['subject']}\n{item['body']}")
    quote = st.session_state.get(f"quote-{key}")
    upload = None
    extra, too_big = {}, False
    if quote:
        st.success(f"Le devis {quote[0]} sera joint à la réponse.")
        quote_preview(key)
        extra = {"attachment": {"name": quote[0], "content": base64.b64encode(quote[1]).decode()}}
    else:
        upload = st.file_uploader("Joindre un fichier (5 Mo maximum)", key=f"up-{item['id']}")
    if upload is not None:
        too_big = upload.size > MAX_FILE
        if too_big:
            st.error("Fichier trop gros : 5 Mo maximum.")
        else:
            extra = {"attachment": {
                "name": upload.name,
                "content": base64.b64encode(upload.getvalue()).decode(),
            }}
    unchanged = text.strip() == proposed.strip()
    with st.container(horizontal=True):
        # Un seul bouton : il envoie toujours le texte affiche.
        send = st.button("Accepter et envoyer" if unchanged else "Envoyer ma version", key="send",
                         type="primary", icon=":material/send:", disabled=too_big or not text.strip())
        reject = st.button("Refuser", key="reject")
    if send:
        done = "Réponse validée, envoi en cours."
        if unchanged:
            decide(item["id"], "accept", done, json=extra, timeout=60)
        else:
            decide(item["id"], "edit", done, json={"text": text, **extra}, timeout=60)
    if reject:
        decide(item["id"], "reject", "Réponse refusée, rien n'a été envoyé.")


FEEDBACK = {
    "too_long": "Trop longue", "too_short": "Trop courte", "tone": "Mauvais ton",
    "invented": "Information inventée", "off_topic": "Ne répond pas à la demande",
    "language": "Fautes ou mauvaise langue", "slow": "Trop lente à arriver",
}


def feedback_form(item: dict) -> None:
    """Note sur la reponse proposee : independante de la decision d'envoi."""
    if not item["proposed_reply"]:
        return
    key, rating = item["id"], item.get("rating")
    title = f"Votre note : {rating} sur 5" if rating else "Noter la réponse proposée"
    with st.expander(title, icon=":material/star:"), st.form(f"rate-{key}", border=False):
        # st.feedback compte de 0 a 4.
        if rating:
            st.session_state.setdefault(f"stars-{key}", rating - 1)
        stars = st.feedback("stars", key=f"stars-{key}")
        chosen = st.pills("Ce qui ne va pas", list(FEEDBACK), selection_mode="multi",
                          default=item.get("feedback_tags") or [], format_func=FEEDBACK.get,
                          key=f"tags-{key}")
        comment = st.text_area("Commentaire", item.get("feedback_comment") or "", max_chars=500,
                               key=f"comment-{key}")
        if st.form_submit_button("Enregistrer la note"):
            if stars is None:
                st.warning("Choisissez d'abord un nombre d'étoiles.")
                return
            saved = call("PUT", f"/suggestions/{key}/feedback",
                         json={"rating": stars + 1, "tags": chosen, "comment": comment})
            if saved.status_code == 200:
                item.update(saved.json())
                st.toast("Note enregistrée.")
            else:
                st.error(error_message(saved))


def pending_page() -> None:
    items = PENDING
    st.title("À valider", anchor=False)
    if not items:
        lead("Rien ne part sans votre accord.")
        empty("Tout est traité", "Les nouveaux messages arrivent ici avec une réponse proposée.")
        return
    lead("Relisez, corrigez si besoin, puis envoyez. Rien ne part sans votre accord.")
    left, right = st.columns([1, 1.9], gap="medium")
    with left, st.container(key="list-pending", gap=None):
        item = message_list(items, "open_pending")
    with right, st.container(key="reader"):
        show_message(item)
        category_fix(item)
        reply_form(item)
        feedback_form(item)


def category_fix(item: dict) -> None:
    """Corriger le tri : ces exemples servent au reentrainement."""
    current = item.get("corrected_category") or item["category"]
    options = list(CATEGORY)
    chosen = st.selectbox("Type de demande (corrigez-le s'il est faux)", options,
                          index=options.index(current) if current in options else len(options) - 1,
                          format_func=CATEGORY.get, key=f"category-{item['id']}")
    if chosen != current:
        saved = call("POST", f"/suggestions/{item['id']}/category", json={"category": chosen})
        if saved.status_code == 200:
            item["corrected_category"] = chosen
            st.toast("Correction enregistrée.")
        else:
            st.error(error_message(saved))
    if item.get("triage_version"):
        version = item["triage_version"]
        st.caption("Classé par les règles." if version == "regles" else f"Classé par le modèle {version}.")


def history_page() -> None:
    st.title("Historique", anchor=False)
    response = call("GET", "/messages", params={"limit": 200})
    if response.status_code != 200:
        st.error(error_message(response))
        return
    items = response.json()
    if not items:
        empty("Aucun message pour le moment", "Reliez une boîte dans « Mes comptes » pour commencer.")
        return

    search = st.text_input("Rechercher", placeholder="Rechercher un expéditeur ou un objet",
                           icon=":material/search:", label_visibility="collapsed").strip().lower()
    one, two, three, four = st.columns(4)
    channels = one.multiselect(
        "Plateforme", sorted({i["channel"] for i in items}),
        format_func=lambda c: CHANNEL.get(c, c), placeholder="Toutes",
    )
    categories = two.multiselect(
        "Demande", sorted({i["category"] for i in items}),
        format_func=lambda c: CATEGORY.get(c, c), placeholder="Toutes",
    )
    statuses = three.multiselect(
        "État", sorted({i["status"] for i in items}),
        format_func=lambda s: STATUS.get(s, s), placeholder="Tous",
    )
    order = four.selectbox("Trier par", ["Plus récents", "Plus anciens", "Urgence"])

    shown = [
        i for i in items
        if (not channels or i["channel"] in channels)
        and (not categories or i["category"] in categories)
        and (not statuses or i["status"] in statuses)
        and search in f"{i['sender']} {i['subject']}".lower()
    ]
    # La liste arrive deja du plus recent au plus ancien ; le tri par urgence garde cet ordre.
    if order == "Plus anciens":
        shown.reverse()
    elif order == "Urgence":
        shown.sort(key=lambda i: {"high": 0, "normal": 1, "low": 2}.get(i["urgency"], 1))
    if not shown:
        empty("Aucun résultat", "Retirez un filtre ou changez la recherche.")
        return
    st.caption(f"{len(shown)} message{'s' if len(shown) > 1 else ''} sur {len(items)}")

    left, right = st.columns([1, 1.9], gap="medium")
    with left, st.container(key="list-history", height=720, border=False, gap=None):
        item = message_list(shown, "open_history", with_status=True)
    with right, st.container(key="reader"):
        show_message(item, with_status=True)
        category_fix(item)
        if item["final_text"]:
            st.html(f'<div class="label">Réponse validée</div><div class="copy">{escape(item["final_text"])}</div>')
        if item.get("reply_attachment"):
            st.text("Fichier joint : " + item["reply_attachment"])
        feedback_form(item)


PERIODS = {7: "7 jours", 30: "30 jours", 90: "90 jours", 0: "Tout"}
CHANNEL_COLOR = {"gmail": "#C92F45", "telegram": "#2A78D6"}


def percent(rate) -> str:
    return "–" if rate is None else f"{rate * 100:.0f} %"


def duration(seconds) -> str:
    if seconds is None:
        return "–"
    if seconds < 3600:
        return f"{seconds / 60:.0f} min"
    return f"{seconds / 3600:.1f} h".replace(".", ",") if seconds < 86400 else f"{seconds / 86400:.0f} j"


def bars(rows: list[tuple[str, int]]) -> None:
    top = max(n for _, n in rows)
    st.html('<div class="bars">' + "".join(
        f'<span>{escape(name)}</span><i style="width:{100 * n / top:.0f}%"></i><b>{n}</b>'
        for name, n in rows
    ) + "</div>")


def timeline(per_day: list[dict], days: int) -> tuple[list[tuple[str, dict]], str]:
    """Une colonne par jour, ou par semaine au-dela de 45 jours ; les jours vides restent visibles."""
    counts = {date.fromisoformat(d["date"]): d["counts"] for d in per_day}
    today = datetime.now(timezone.utc).date()
    first = today - timedelta(days=days - 1) if days else min(counts, default=today)
    step = 7 if (today - first).days >= 45 else 1
    columns = []
    start = first
    while start <= today:
        total = Counter()
        for offset in range(step):
            total.update(counts.get(start + timedelta(days=offset), {}))
        columns.append((f"{start.day} {MONTHS[start.month - 1]}", dict(total)))
        start += timedelta(days=step)
    return columns, "par semaine" if step == 7 else "par jour"


def volume_chart(columns: list[tuple[str, dict]], channels: list[str]) -> None:
    top = max(sum(c.values()) for _, c in columns) or 1
    every = max(1, round(len(columns) / 7))
    html = []
    for index, (label, counts) in enumerate(columns):
        total = sum(counts.values())
        detail = ", ".join(f"{CHANNEL.get(c, c)} : {counts[c]}" for c in channels if counts.get(c))
        parts = "".join(
            f'<i style="height:{100 * counts[c] / top:.1f}%;background:{CHANNEL_COLOR.get(c, "#52617A")}"></i>'
            for c in channels if counts.get(c))
        html.append(f'<div title="{label} : {total} message(s){" — " + detail if detail else ""}">'
                    f'<b>{total or ""}</b><p>{parts}</p><time>{label if index % every == 0 else ""}</time></div>')
    legend = "".join(f'<span style="--c:{CHANNEL_COLOR.get(c, "#52617A")}">{CHANNEL.get(c, c)}</span>'
                     for c in channels)
    st.html(f'<div class="columns">{"".join(html)}</div><div class="legend">{legend}</div>')


def dashboard_page() -> None:
    st.title("Tableau de bord", anchor=False)
    one, two, three = st.columns([1.3, 1.3, 1])
    channel = one.segmented_control("Plateforme", ["", "gmail", "telegram"], default="",
                                    format_func=lambda c: CHANNEL.get(c, "Toutes"), key="dash-channel")
    days = two.segmented_control("Période", list(PERIODS), default=30, format_func=PERIODS.get,
                                 key="dash-days")
    category = three.selectbox("Type de demande", [""] + list(CATEGORY), key="dash-category",
                               format_func=lambda c: CATEGORY.get(c, "Toutes"))
    days = 30 if days is None else days
    params = {k: v for k, v in (("channel", channel), ("days", days), ("category", category)) if v}
    response = call("GET", "/stats", params=params)
    if response.status_code != 200:
        st.error(error_message(response))
        return
    data = response.json()
    if not data["total"]:
        empty("Aucun message sur cette sélection", "Choisissez une période plus longue ou retirez un filtre.")
        return

    drift = data.get("drift") or {}
    if drift.get("alert"):
        st.warning(f"Les réponses proposées sont moins bien acceptées : {percent(drift['recent'])} "
                   f"sur 7 jours contre {percent(drift['overall'])} en moyenne. "
                   "Vérifiez votre profil ou réentraînez le tri.")

    previous = data["previous_total"]
    compared = "messages reçus" if previous is None else f"messages reçus ({previous} la période d'avant)"
    urgent = data["urgent_pending"]
    waiting_text = f"en attente, dont {urgent} urgent{'s' if urgent > 1 else ''}" if urgent else "en attente"
    figures = [
        (data["total"], compared),
        (data["pending"], waiting_text),
        (percent(data["acceptance_rate"]), "acceptées sans modification"),
        (duration(data["mean_decision_seconds"]), "en moyenne avant votre décision"),
    ]
    st.html('<div class="figures">' + "".join(
        f"<div><strong>{value}</strong><span>{text}</span></div>" for value, text in figures) + "</div>")

    columns, unit = timeline(data["per_day"], days)
    channels = [c for c in CHANNEL if c in data["by_channel"]]
    st.subheader(f"Messages reçus {unit}", anchor=False)
    volume_chart(columns, channels)

    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("Vos décisions", anchor=False)
        parts = [("Acceptées", data["accepted"], "#17594A"), ("Modifiées", data["edited"], "#6C8FD6"),
                 ("Refusées", data["rejected"], "#C92F45")]
        if any(n for _, n, _ in parts):
            st.html(
                '<div class="split">' + "".join(
                    f'<i style="flex:{n};background:{c}"></i>' for _, n, c in parts if n
                ) + '</div><div class="legend">' + "".join(
                    f'<span style="--c:{c}">{name} : <b>{n}</b></span>' for name, n, c in parts
                ) + "</div>"
            )
        else:
            st.caption("Aucune décision sur cette sélection.")
        st.caption(f"{data['sent']} réponses envoyées, {data['ignored']} messages sans réponse nécessaire, "
                   f"{data['uncertain']} au tri incertain, {data['suspicious']} suspect(s).")
    with right:
        st.subheader("Ce qu'on vous demande", anchor=False)
        counts = Counter()
        for name, n in data["by_category"].items():
            counts[CATEGORY.get(name, "Autre")] += n
        bars(counts.most_common())

    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("Par plateforme", anchor=False)
        st.dataframe(pd.DataFrame([{
            "Plateforme": CHANNEL.get(c, c), "Reçus": data["channels"][c]["total"],
            "En attente": data["channels"][c]["pending"],
            "Acceptées telles quelles": percent(data["channels"][c]["acceptance_rate"]),
            "Délai moyen": duration(data["channels"][c]["mean_decision_seconds"]),
        } for c in channels]), hide_index=True, width="stretch")
    with right:
        st.subheader("Qui vous écrit le plus", anchor=False)
        if data["top_senders"]:
            bars([(person(s["sender"])[0][:40], s["count"]) for s in data["top_senders"]])

    feedback = data.get("feedback") or {}
    st.subheader("Vos notes sur les réponses", anchor=False)
    if feedback.get("count"):
        st.caption(f"Moyenne : {feedback['mean']} sur 5, sur {feedback['count']} réponse(s) notée(s).")
        if feedback["tags"]:
            bars(sorted(((FEEDBACK.get(t, t), n) for t, n in feedback["tags"].items()),
                        key=lambda row: -row[1]))
        st.dataframe(pd.DataFrame([{"Version de la consigne": v, "Notes": f["count"], "Moyenne": f["mean"]}
                                   for v, f in feedback["by_prompt"].items()]),
                     hide_index=True, width="stretch")
    else:
        st.caption("Aucune réponse notée sur cette sélection.")
    rules = call("GET", "/ai/reply-rules")
    if rules.status_code == 200 and rules.json():
        st.markdown("**Consignes ajoutées au modèle d'après vos notes**")
        for name, lines in rules.json().items():
            for line in lines:
                st.text(f"{CHANNEL.get(name, name)} : {line}")
    else:
        st.caption("Aucune consigne ajoutée : un critère doit être coché au moins 2 fois.")

    table = pd.DataFrame([{"Date (début)": label, **{CHANNEL.get(c, c): counts.get(c, 0) for c in channels}}
                          for label, counts in columns])
    with st.expander("Voir les chiffres en tableau"):
        st.dataframe(table, hide_index=True, width="stretch")
        if st.button("Préparer mes messages corrigés (réentraînement)"):
            rows = call("GET", "/stats/training-data").json()
            if rows:
                st.download_button(f"Télécharger {len(rows)} message(s)",
                                   "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                                   "messages-valides.jsonl", "application/jsonl")
            else:
                st.caption("Aucune catégorie corrigée pour le moment.")
        st.download_button("Télécharger en CSV", table.to_csv(index=False).encode("utf-8-sig"),
                           "messages.csv", "text/csv", icon=":material/download:")


def profile_page() -> None:
    st.title("Mon profil", anchor=False)
    lead("L'assistant s'en sert pour écrire comme vous. N'y mettez ni mot de passe ni numéro de carte.")
    names = {"general": "Général"} | {
        c: f"![{n}](app/static/{c}.svg) {n}" for c, n in CHANNEL.items()
    }
    channel = st.segmented_control("Profil pour", list(names), format_func=names.get,
                                   default="general", required=True) or "general"
    if channel == "general":
        st.caption("Utilisé partout où une plateforme n'a pas son propre profil.")
    elif channel == "gmail":
        st.caption("Laissé vide, c'est le profil général qui s'applique.")
    else:
        st.caption("Utilisé pour les conversations Telegram où vous avez activé les suggestions.")
    response = call("GET", "/ai/profile", params={"channel": channel})
    if response.status_code != 200:
        st.error(error_message(response))
        return
    with st.form(f"profile-{channel}", border=False):
        content = st.text_area(
            "Qui êtes-vous et comment voulez-vous répondre ?",
            response.json()["content"],
            height=340,
            key=f"profile-text-{channel}",
            max_chars=1500,
            placeholder=(
                "Je suis ... (professeur de ..., responsable de ...).\n"
                "On m'écrit surtout pour ...\n"
                "Ton : vouvoiement, court et cordial.\n"
                "Je signe : ..."
            ),
        )
        if st.form_submit_button("Enregistrer le profil", type="primary"):
            saved = call("PUT", "/ai/profile", params={"channel": channel}, json={"content": content})
            if saved.status_code == 200:
                st.success("Profil enregistré. Il s'applique aux prochains messages.")
            else:
                st.error(error_message(saved))
    if channel == "general":
        ignore_form()
    if channel == "telegram":
        st.subheader("Informations écrites sur vos devis", anchor=False)
        st.caption("Le nom du client se choisit à la création de chaque devis.")
        quote_settings_form()


def ignore_form() -> None:
    st.subheader("Messages à ignorer", anchor=False)
    st.caption("Ils restent dans l'historique, mais aucune réponse n'est préparée.")
    response = call("GET", "/ai/ignore")
    if response.status_code != 200:
        st.error(error_message(response))
        return
    rules = response.json()
    with st.form("ignore", border=False):
        contacts = st.text_area("Contacts, un par ligne (adresse, domaine ou nom)",
                                "\n".join(rules["contacts"]), height=110,
                                placeholder="newsletter@exemple.com\n@publicite.com")
        categories = st.multiselect("Types de demande", list(CATEGORY), rules["categories"],
                                    format_func=CATEGORY.get, placeholder="Aucun")
        if st.form_submit_button("Enregistrer la liste"):
            saved = call("PUT", "/ai/ignore",
                         json={"contacts": contacts.splitlines(), "categories": categories})
            if saved.status_code == 200:
                st.success("Liste enregistrée. Elle s'applique aux prochains messages.")
            else:
                st.error(error_message(saved))


def notification_settings() -> None:
    st.subheader("Notifications sur Telegram", anchor=False)
    response = call("GET", "/notifications/status")
    if response.status_code != 200:
        st.caption("Service de notification indisponible.")
        return
    state = response.json()
    if not state["configured"]:
        st.caption("Pour les activer : créez un bot avec @BotFather, mettez son jeton dans .env "
                   "(TELEGRAM_BOT_TOKEN), puis relancez l'application.")
    elif state["linked"]:
        st.caption(f"Activées : @{state['bot']} vous envoie chaque réponse à valider.")
        if st.button("Désactiver les notifications"):
            call("DELETE", "/notifications/link")
            st.rerun()
    else:
        st.caption("Le bot vous enverra l'expéditeur, un extrait du message et la réponse proposée : "
                   "ces textes passent alors par les serveurs de Telegram.")
        if st.button("Activer les notifications"):
            answer = call("POST", "/notifications/link")
            if answer.status_code == 200:
                st.link_button("Ouvrir Telegram et appuyer sur Démarrer", answer.json()["url"], type="primary")
                st.caption("Ce lien fonctionne une fois, pendant 10 minutes.")
            else:
                st.error(error_message(answer))


def accounts_page() -> None:
    st.title("Mes comptes", anchor=False)
    lead("Les boîtes que l'assistant peut lire. Vous pouvez les déconnecter à tout moment.")
    response = call("GET", "/channels/accounts")
    if response.status_code != 200:
        st.error(error_message(response))
        return
    for account in response.json():
        with st.container(key=f"platform-{account['id']}", horizontal=True, vertical_alignment="center"):
            state = "Connecté" if account["status"] == "active" else "À reconnecter"
            st.html(f'<div class="platform">{logo(account["channel"])}<div>'
                    f"<b>{escape(account['label'])}</b><br><span>{state}</span></div></div>")
            if st.button("Déconnecter", key=f"d-{account['id']}"):
                call("DELETE", f"/channels/accounts/{account['id']}")
                st.rerun()
    with st.container(key="platform-gmail", horizontal=True, vertical_alignment="center"):
        st.html(f'<div class="platform">{logo("gmail")}<div><b>Ajouter une boîte Gmail</b><br>'
                "<span>Google vous demandera d'autoriser la lecture et l'envoi.</span></div></div>")
        if st.button("Connecter Gmail", type="primary"):
            answer = call("POST", "/channels/gmail/connect")
            if answer.status_code == 200:
                st.link_button("Autoriser chez Google", answer.json()["authorization_url"], type="primary")
            else:
                st.error(error_message(answer))
    if not any(a["channel"] == "telegram" and a["status"] == "active" for a in response.json()):
        telegram_login()
    notification_settings()


def telegram_login() -> None:
    """Numero, code, puis mot de passe de verification si le compte en a un."""
    with st.container(key="platform-telegram"):
        st.html(f'<div class="platform">{logo("telegram")}<div><b>Ajouter un compte Telegram</b><br>'
                "<span>Discussions privées seulement. L'IA n'intervient que pour les personnes "
                "que vous activez.</span></div></div>")
    status = call("GET", "/channels/telegram/status")
    if status.status_code != 200 or not status.json().get("configured"):
        st.info("Ajoutez TELEGRAM_API_ID et TELEGRAM_API_HASH dans le fichier .env, puis relancez.")
        return
    step = st.session_state.get("tg_step", "phone")
    fields = {
        "phone": ("Numéro du compte, avec l'indicatif (+212...)", "start", "Recevoir le code"),
        "code": ("Code reçu dans Telegram ou par SMS", "code", "Valider le code"),
        "password": ("Mot de passe de vérification en deux étapes", "password", "Se connecter"),
    }
    label, action, button = fields[step]
    with st.form(f"tg-{step}", clear_on_submit=True, border=False):
        value = st.text_input(label, type="password" if step == "password" else "default")
        submitted = st.form_submit_button(button, type="primary")
    if step != "phone" and st.button("Recommencer", key="tg-restart"):
        st.session_state.tg_step = "phone"
        st.rerun()
    if not submitted or not value:
        return
    if step != "password":
        value = value.replace(" ", "")
    response = call("POST", f"/channels/telegram/login/{action}", timeout=60, json={step: value})
    if response.status_code != 200:
        st.error(error_message(response))
        return
    result = response.json()["status"]
    if result == "connected":
        st.session_state.pop("tg_step", None)
        st.session_state.flash = "Telegram connecté."
    else:
        st.session_state.tg_step = "code" if result == "code_sent" else "password"
    st.rerun()


def consent_label(chat: dict) -> str:
    if chat["enabled"]:
        return "  (suggestions activées)"
    return {"pending": "  (accord demandé)", "declined": "  (sans accord)"}.get(chat.get("consent"), "")


def telegram_consent_form() -> None:
    saved = call("GET", "/channels/telegram/consent-settings")
    if saved.status_code != 200:
        return
    current = saved.json()
    state = "activée" if current["auto"] else "désactivée"
    with st.expander(f"Demande d'accord automatique ({state})"):
        with st.form("tg-consent", border=False):
            auto = st.toggle("Envoyer cette demande aux personnes qui m'écrivent", value=current["auto"])
            message = st.text_area("Message envoyé", value=current["message"], max_chars=1000, height=150)
            st.caption("Une seule fois par personne, 20 demandes par jour au maximum. La conversation "
                       "s'active quand la personne répond OUI.")
            if st.form_submit_button("Enregistrer", type="primary"):
                done = call("PUT", "/channels/telegram/consent-settings",
                            json={"auto": auto, "message": message})
                if done.status_code == 204:
                    st.session_state.flash = "Réglage enregistré."
                    st.rerun()
                st.error(error_message(done))


def telegram_page() -> None:
    st.title("Telegram", anchor=False)
    lead("Vos discussions privées. L'IA ne lit que celles où la personne a donné son accord.")
    response = call("GET", "/channels/telegram/chats", timeout=60)
    if response.status_code == 404:
        empty("Telegram n'est pas connecté", "Ajoutez votre compte dans « Mes comptes ».")
        return
    if response.status_code != 200:
        st.error(error_message(response))
        return
    telegram_consent_form()
    chats = {c["chat_id"]: c for c in response.json()}
    if not chats:
        empty("Aucune discussion privée", "Les personnes qui vous écrivent apparaîtront ici.")
        return
    chat_id = st.selectbox(
        "Conversation", list(chats),
        format_func=lambda i: chats[i]["name"] + consent_label(chats[i]),
    )
    chat = chats[chat_id]
    path = f"/channels/telegram/chats/{chat_id}"

    with st.container(key="reader"):
        if chat["enabled"]:
            st.success("Suggestions activées : les nouveaux messages arrivent dans « À valider ».")
            if st.button("Désactiver les suggestions", key=f"tg-off-{chat_id}"):
                call("DELETE", f"{path}/suggestions")
                st.rerun()
        else:
            agreed = st.checkbox("Cette personne a accepté que l'IA lise nos messages, y compris les derniers "
                                 "échanges, pour me proposer des réponses", key=f"tg-agree-{chat_id}")
            if st.button("Activer les suggestions", key=f"tg-on-{chat_id}", type="primary",
                         disabled=not agreed):
                done = call("PUT", f"{path}/suggestions", json={"consent": True}, timeout=60)
                if done.status_code == 204:
                    st.rerun()
                st.error(error_message(done))

        history = call("GET", f"{path}/messages", timeout=60)
        if history.status_code != 200:
            st.error(error_message(history))
            return
        for message in history.json():
            who = "Vous" if message["mine"] else chat["name"]
            files = "".join(f"\n[fichier : {name}]" for name in message["files"])
            st.html(f'<div class="label">{escape(who)} · {when(message["date"])}</div>'
                    f'<div class="letter">{escape(message["text"] + files)}</div>')
        with st.form(f"tg-send-{chat_id}", clear_on_submit=True, border=False):
            text = st.text_area("Écrire vous-même", max_chars=5000)
            if st.form_submit_button("Envoyer", type="primary", icon=":material/send:") and text.strip():
                sent = call("POST", f"{path}/send", json={"text": text}, timeout=60)
                if sent.status_code == 204:
                    st.session_state.flash = "Message envoyé."
                    st.rerun()
                st.error(error_message(sent))


css("style.css")

if "code" in st.query_params:
    code = st.query_params["code"]
    st.query_params.clear()
    answer = call("POST", "/auth/google/exchange", json={"code": code})
    if answer.status_code == 200:
        st.session_state.token = answer.json()["access_token"]
    else:
        st.error(error_message(answer))

restore_session()
if "token" not in st.session_state:
    if st.session_state.get("signed_out"):
        write_cookie("")
    login_page()
    st.stop()

if "flash" in st.session_state:
    st.toast(st.session_state.pop("flash"), icon=":material/check:")

waiting = call("GET", "/suggestions", params={"status": "pending"})
if waiting.status_code != 200:
    st.error(error_message(waiting))
PENDING = waiting.json() if waiting.status_code == 200 else []

PAGES = {
    "À valider": (pending_page, ":material/rate_review:"),
    "Historique": (history_page, ":material/history:"),
    "Telegram": (telegram_page, ":material/forum:"),
    "Devis": (quote_page, ":material/receipt_long:"),
    "Tableau de bord": (dashboard_page, ":material/bar_chart:"),
    "Mon profil": (profile_page, ":material/edit_note:"),
    "Mes comptes": (accounts_page, ":material/link:"),
}
page = st.session_state.setdefault("page", "À valider")
with st.sidebar:
    st.html('<div class="brand"><img src="app/static/logo.svg" alt="">Assistant de réponses</div>')
    for name, (_, icon) in PAGES.items():
        label = f"{name} ({len(PENDING)})" if name == "À valider" and PENDING else name
        if st.button(label, key=f"nav-{name}", icon=icon, width="stretch",
                     type="primary" if name == page else "secondary"):
            st.session_state.page = name
            st.rerun()
    with st.container(key="side-foot"):
        if st.button("Actualiser", icon=":material/refresh:", width="stretch"):
            st.rerun()
        if st.button("Se déconnecter", icon=":material/logout:", width="stretch"):
            sign_out()
            st.rerun()
write_cookie(st.session_state.token)
PAGES[page][0]()
