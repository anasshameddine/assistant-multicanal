"""Interface web : connexion, validation des reponses, historique, tableau de bord."""

import os

import httpx
import streamlit as st

API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000/api/v1")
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
    try:
        response = httpx.request(method, API_URL + path, headers=headers, timeout=15, **kwargs)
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
    with st.form("login"):
        email = st.text_input("Adresse e-mail")
        password = st.text_input("Mot de passe", type="password")
        if st.form_submit_button("Se connecter"):
            response = call("POST", "/auth/token", json={"email": email, "password": password})
            if response.status_code == 200:
                st.session_state.token = response.json()["access_token"]
                st.rerun()
            st.error(error_message(response))


def show_message(item: dict) -> None:
    # st.text : le contenu recu n'est jamais interprete (ni markdown, ni HTML).
    st.text(f"De : {item['sender']}")
    st.text(f"Objet : {item['subject']}")
    st.text_area("Message reçu", item["body"], disabled=True, key=f"body-{item['id']}")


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
            accept, edit, reject = st.columns(3)
            unchanged = text.strip() == proposed.strip()
            if accept.button("Accepter et envoyer", key=f"a-{item['id']}", type="primary",
                             disabled=not (proposed and unchanged)):
                decide(item["id"], "accept")
            if edit.button("Envoyer ma version", key=f"e-{item['id']}",
                           disabled=unchanged or not text.strip()):
                decide(item["id"], "edit", json={"text": text})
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


if "token" not in st.session_state:
    login_page()
    st.stop()

if "flash" in st.session_state:
    st.success(st.session_state.pop("flash"))
page = st.sidebar.radio("Menu", ["À valider", "Historique", "Tableau de bord"])
if st.sidebar.button("Actualiser"):
    st.rerun()
if st.sidebar.button("Se déconnecter"):
    st.session_state.clear()
    st.rerun()
st.title(page)
{"À valider": pending_page, "Historique": history_page, "Tableau de bord": dashboard_page}[page]()
