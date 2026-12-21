# Assistant de reponses multicanal

Assistant qui lit les messages Gmail et Telegram, propose une reponse et l'envoie
seulement apres validation de l'utilisateur.

Architecture : 5 microservices FastAPI (auth, channels, ai, suggestions, notification)
derriere Traefik, communication par evenements RabbitMQ, PostgreSQL, interface Streamlit.

Statut : en construction (T0).
