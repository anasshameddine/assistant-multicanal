"""Interface web : connexion, validation des reponses, historique, tableau de bord."""

import base64
import os

import httpx
import streamlit as st

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000/api/v1")
# Adresse vue par le navigateur (API_URL est l'adresse interne a Docker).
GOOGLE_LOGIN_URL = os.environ.get("PUBLIC_API_URL", "http://127.0.0.1:8000/api/v1") + "/auth/google/login"
STATUS = {
    "pending": "En attente",
    "accepted": "Acceptée, envoi en cours",
    "edited": "Modifiée, envoi en cours",
    "sent": "Envoyée",
    "rejected": "Refusée",
    "ignored": "Sans réponse nécessaire",
}

st.set_page_config(page_title="Assistant de réponses", page_icon="✉️")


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


def login_page() -> None:
    st.title("Assistant de réponses")
    st.link_button("Continuer avec Google", GOOGLE_LOGIN_URL, type="primary")
    st.caption("Ou avec une adresse e-mail et un mot de passe :")
    with st.form("login"):
        email = st.text_input("Adresse e-mail")
        password = st.text_input("Mot de passe", type="password")
        if st.form_submit_button("Se connecter"):
            response = call("POST", "/auth/token", json={"email": email, "password": password})
            if response.status_code == 200:
                st.session_state.token = response.json()["access_token"]
                st.rerun()
            st.error(error_message(response))


def show_attachment(item: dict, index: int, name: str) -> None:
    key = f"file-{item['id']}-{index}"
    st.text(name)
    if key not in st.session_state:
        if not st.button("Ouvrir", key=f"open-{key}"):
            return
        path = (f"/channels/accounts/{item['account_id']}/messages/"
                f"{item['external_id']}/attachments/{index}")
        response = call("GET", path, timeout=60)
        if response.status_code != 200:
            st.error(error_message(response))
            return
        st.session_state[key] = response.content
    content = st.session_state[key]
    st.download_button("Télécharger", content, file_name=name, key=f"dl-{key}")
    if content.startswith(b"%PDF"):
        st.pdf(content, height=500, key=f"pdf-{key}")
    elif name.lower().endswith((".png", ".jpg", ".jpeg")):
        st.image(content)


def show_message(item: dict) -> None:
    # st.text : le contenu recu n'est jamais interprete (ni markdown, ni HTML).
    st.text(f"De : {item['sender']}")
    st.text(f"Objet : {item['subject']}")
    st.text_area("Message reçu", item["body"], disabled=True, key=f"body-{item['id']}")
    if item.get("attachments"):
        st.caption("Pièces jointes : lues dans Gmail à votre demande, jamais enregistrées ni données à l'IA.")
        for index, name in enumerate(item["attachments"]):
            show_attachment(item, index, name)


def decide(item_id: str, action: str, **kwargs) -> None:
    response = call("POST", f"/suggestions/{item_id}/{action}", **kwargs)
    if response.status_code == 200:
        st.session_state.flash = "Décision enregistrée."
        st.rerun()
    st.error(error_message(response))


def pending_page() -> None:
    response = call("GET", "/suggestions", params={"status": "pending"})
    if response.status_code != 200:
        st.error(error_message(response))
        return
    items = response.json()
    if not items:
        st.info("Aucune réponse en attente.")
        return
    for item in items:
        with st.container(border=True):
            st.caption(f"Catégorie : {item['category']} · Urgence : {item['urgency']}")
            if item["suspicious"]:
                st.warning("Message suspect : il contient peut-être des consignes piégées.")
            elif item["uncertain"]:
                st.info("Tri incertain : relisez attentivement.")
            show_message(item)
            proposed = item["proposed_reply"] or ""
            if not proposed:
                st.info("Aucune réponse générée : écrivez la vôtre.")
            text = st.text_area("Réponse proposée", proposed, height=180, key=f"reply-{item['id']}")
            upload = st.file_uploader(
                "Joindre un fichier à la réponse (5 Mo maximum)", key=f"up-{item['id']}"
            )
            extra, too_big = {}, False
            if upload is not None:
                too_big = upload.size > 5 * 1024 * 1024
                if too_big:
                    st.error("Fichier trop gros : 5 Mo maximum.")
                else:
                    extra = {"attachment": {
                        "name": upload.name,
                        "content": base64.b64encode(upload.getvalue()).decode(),
                    }}
            accept, edit, reject = st.columns(3)
            unchanged = text.strip() == proposed.strip()
            if accept.button("Accepter et envoyer", key=f"a-{item['id']}", type="primary",
                             disabled=too_big or not (proposed and unchanged)):
                decide(item["id"], "accept", json=extra, timeout=60)
            if edit.button("Envoyer ma version", key=f"e-{item['id']}",
                           disabled=too_big or unchanged or not text.strip()):
                decide(item["id"], "edit", json={"text": text, **extra}, timeout=60)
            if reject.button("Refuser", key=f"r-{item['id']}"):
                decide(item["id"], "reject")


def history_page() -> None:
    response = call("GET", "/messages", params={"limit": 100})
    if response.status_code != 200:
        st.error(error_message(response))
        return
    for item in response.json():
        label = f"{item['created_at'][:16].replace('T', ' ')} · {STATUS.get(item['status'], item['status'])}"
        with st.expander(label):
            show_message(item)
            if item["final_text"]:
                st.text_area("Texte validé", item["final_text"], disabled=True, key=f"final-{item['id']}")
                if item.get("reply_attachment"):
                    st.text("Fichier joint : " + item["reply_attachment"])


def dashboard_page() -> None:
    response = call("GET", "/stats")
    if response.status_code != 200:
        st.error(error_message(response))
        return
    data = response.json()
    first, second, third = st.columns(3)
    first.metric("En attente", data["pending"])
    rate = data["acceptance_rate"]
    second.metric("Taux d'acceptation", "-" if rate is None else f"{rate:.0%}")
    delay = data["mean_decision_seconds"]
    third.metric("Délai moyen de décision", "-" if delay is None else f"{delay / 60:.1f} min")
    st.write(
        f"Messages : {data['total']} · acceptées : {data['accepted']} · "
        f"modifiées : {data['edited']} · refusées : {data['rejected']}"
    )


def profile_page() -> None:
    response = call("GET", "/ai/profile")
    if response.status_code != 200:
        st.error(error_message(response))
        return
    st.write("L'assistant s'en sert pour répondre à ta place. N'y mets ni mot de passe ni numéro de carte.")
    with st.form("profile"):
        content = st.text_area(
            "Qui es-tu et comment veux-tu répondre ?",
            response.json()["content"],
            height=220,
            max_chars=1500,
            placeholder=(
                "Je m'appelle ... Je suis ... (étudiant, gérant de ...).\n"
                "Cette boîte sert à ... (travail, études, personnel).\n"
                "Ton : vouvoiement, court et cordial. Je signe : ...\n"
                "Pour un devis : demander le besoin précis et le délai."
            ),
        )
        if st.form_submit_button("Enregistrer"):
            saved = call("PUT", "/ai/profile", json={"content": content})
            if saved.status_code == 200:
                st.success("Profil enregistré. Il s'applique aux prochains messages.")
            else:
                st.error(error_message(saved))


def accounts_page() -> None:
    response = call("GET", "/channels/accounts")
    if response.status_code != 200:
        st.error(error_message(response))
        return
    accounts = response.json()
    if not accounts:
        st.info("Aucune boîte reliée.")
    for account in accounts:
        with st.container(border=True):
            st.text(f"{account['channel']} · {account['label']} · {account['status']}")
            if st.button("Déconnecter", key=f"d-{account['id']}"):
                call("DELETE", f"/channels/accounts/{account['id']}")
                st.rerun()
    if st.button("Connecter une boîte Gmail"):
        answer = call("POST", "/channels/gmail/connect")
        if answer.status_code == 200:
            st.link_button("Autoriser chez Google", answer.json()["authorization_url"], type="primary")
        else:
            st.error(error_message(answer))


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
    st.success(st.session_state.pop("flash"))
page = st.sidebar.radio("Menu", ["À valider", "Historique", "Tableau de bord", "Mon profil", "Mes comptes"])
if st.sidebar.button("Actualiser"):
    st.rerun()
if st.sidebar.button("Se déconnecter"):
    st.session_state.clear()
    st.rerun()
st.title(page)
{"À valider": pending_page, "Historique": history_page, "Tableau de bord": dashboard_page,
 "Mon profil": profile_page, "Mes comptes": accounts_page}[page]()
