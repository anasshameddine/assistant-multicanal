"""Interface web : connexion, validation des reponses, historique, tableau de bord."""

import base64
import os
import re
from collections import Counter
from datetime import datetime
from email.utils import parseaddr
from html import escape
from pathlib import Path

import httpx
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
CHANNEL = {"gmail": "Gmail", "telegram": "Telegram", "discord": "Discord"}

HERE = Path(__file__).parent
MONTHS = ("janv.", "févr.", "mars", "avr.", "mai", "juin",
          "juil.", "août", "sept.", "oct.", "nov.", "déc.")
MAX_FILE = 5 * 1024 * 1024

st.set_page_config(page_title="Assistant de réponses", page_icon=str(HERE / "static/logo.svg"),
                   layout="wide")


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
        del st.session_state.token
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
                '<div class="pitch">Vos étudiants écrivent.<br>Vous relisez, puis vous envoyez.</div>'
                '<div class="question"><b>Un étudiant</b>'
                "Monsieur, y aura-t-il une séance de rattrapage cette semaine ?</div>"
                '<div class="sheet"><div class="copy">Bonjour,\n'
                "La date du rattrapage vous sera communiquée dès qu'elle sera fixée.\n"
                "Bien cordialement</div>"
                '<img src="app/static/tick.svg" alt=""></div>'
            )
        with access, st.container(key="access"):
            st.title("Connexion", anchor=False)
            lead("Seules les adresses autorisées peuvent entrer avec Google.")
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
        st.caption("Lus dans Gmail à votre demande, jamais enregistrés ni donnés à l'IA.")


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


def reply_form(item: dict) -> None:
    proposed = item["proposed_reply"] or ""
    st.html('<div class="label">Votre réponse</div>')
    if not proposed:
        st.info("Aucune réponse n'a pu être proposée : écrivez la vôtre.")
    text = st.text_area("Votre réponse", proposed, height=280, max_chars=5000,
                        key=f"reply-{item['id']}", label_visibility="collapsed")
    upload = st.file_uploader("Joindre un fichier (5 Mo maximum)", key=f"up-{item['id']}")
    extra, too_big = {}, False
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
        reply_form(item)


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
        if item["final_text"]:
            st.html(f'<div class="label">Réponse validée</div><div class="copy">{escape(item["final_text"])}</div>')
        if item.get("reply_attachment"):
            st.text("Fichier joint : " + item["reply_attachment"])


def dashboard_page() -> None:
    st.title("Tableau de bord", anchor=False)
    response, history = call("GET", "/stats"), call("GET", "/messages", params={"limit": 200})
    for answer in (response, history):
        if answer.status_code != 200:
            st.error(error_message(answer))
            return
    data = response.json()
    rate, delay = data["acceptance_rate"], data["mean_decision_seconds"]
    st.html(
        '<div class="figures">'
        f"<div><strong>{'–' if rate is None else f'{rate:.0%}'.replace('%', ' %')}</strong>"
        "<span>des réponses acceptées sans modification</span></div>"
        f"<div><strong>{data['pending']}</strong><span>en attente de votre avis</span></div>"
        f"<div><strong>{'–' if delay is None else f'{delay / 60:.0f} min'}</strong>"
        "<span>en moyenne avant votre décision</span></div></div>"
    )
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
            st.caption("Aucune décision pour le moment.")
    with right:
        st.subheader("Ce qu'on vous demande", anchor=False)
        counts = Counter(CATEGORY.get(i["category"], "Autre") for i in history.json()).most_common()
        if counts:
            st.html('<div class="bars">' + "".join(
                f'<span>{name}</span><i style="width:{100 * n / counts[0][1]:.0f}%"></i><b>{n}</b>'
                for name, n in counts
            ) + "</div>")
        else:
            st.caption("Aucun message pour le moment.")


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
        st.caption("Plateforme pas encore branchée : ce profil servira dès sa connexion.")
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
    for channel in ("telegram", "discord"):
        with st.container(key=f"platform-{channel}"):
            st.html(f'<div class="platform off">{logo(channel)}<div><b>{CHANNEL[channel]}</b><br>'
                    "<span>Pas encore disponible</span></div></div>")


css("style.css")

if "code" in st.query_params:
    code = st.query_params["code"]
    st.query_params.clear()
    answer = call("POST", "/auth/google/exchange", json={"code": code})
    if answer.status_code == 200:
        st.session_state.token = answer.json()["access_token"]
    else:
        st.error(error_message(answer))

if "token" not in st.session_state:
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
            st.session_state.clear()
            st.rerun()
PAGES[page][0]()
