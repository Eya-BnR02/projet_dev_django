# RecrutIA — Réseau social de recrutement intelligent (Django)

Projet de l'équipe : **Eya Ben Rebah, Sharaf Ouertani, Dhia Dahmen, Amine Rebaya** (TEK-UP).
Deux types de profils (candidat / recruteur) + un administrateur, une IA qui interroge les
candidats et note leur candidature, un matching CV / offre, un calendrier d'entretiens et
une visioconférence enregistrable.

## Démarrage rapide (Windows / PyCharm : remplacer `source venv/bin/activate` par `venv\Scripts\activate`)

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # Windows : copy .env.example .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Ouvrir http://127.0.0.1:8000 (utiliser **localhost / 127.0.0.1** : les navigateurs n'autorisent la
caméra et le micro que sur localhost ou en HTTPS).

> `daphne` est le premier élément de `INSTALLED_APPS` : `runserver` démarre donc un serveur
> **ASGI** qui gère à la fois les pages et les WebSockets de la visioconférence. Rien d'autre à lancer.

Rappels d'entretien par e-mail (en plus de la cloche) : dans un 2e terminal
`python manage.py envoyer_rappels --loop`.

Tests : `python manage.py test` (176 tests).

## Qui a fait quoi

| Dossier | Responsable | Rôle |
|---|---|---|
| `accounts/` | Eya | Inscription avec e-mail vérifié (lien signé) et téléphone vérifié (code SMS), rôles candidat / recruteur / admin, CRUD des profils, suppression de compte, mot de passe oublié |
| `notifications/` | Eya | Cloche, envoi différé, e-mails. Point d'entrée unique : `notifications.services.notifier()` |
| `entretiens/` (calendrier) | Eya | Disponibilités, suggestions de créneaux, conflits, confirmation du candidat, rappels 3 h avant, export .ics |
| `entretiens/` (visio) | Dhia | Salle WebRTC (`consumers.py`, `routing.py`, `static/js/visio.js`), enregistrement privé |
| `matching/` | Amine | Score CV (PDF) / offre (TF-IDF + compétences), classement des candidats, offres recommandées |
| `dashboard/` | Amine | Tableau de bord administrateur : statistiques, CRUD utilisateurs / offres / candidatures (`/gestion/`) |
| `offres/`, `candidatures/` | template | Offres, candidatures, questions IA, note IA |
| *feed, abonnements, likes, commentaires* | Sharaf | à venir (utiliser `notifier()` pour ses notifications) |

## Cycle d'un entretien (un seul modèle `entretiens.Entretien` pour calendrier + visio)

```
PROPOSE ──(le candidat confirme)──► CONFIRME ──(1er arrivé dans la salle)──► EN_COURS ──► TERMINE
   ├── le candidat décline ► REFUSE            └── le recruteur annule ► ANNULE
```

Le **recruteur** crée un entretien depuis le calendrier (bouton « + Nouvel entretien » ou clic / glisser sur un créneau) ou depuis la fiche d'une candidature ; il faut qu'un candidat ait déjà postulé à l'une de ses offres. Le candidat reçoit une notification et confirme ou décline.

La salle de visio n'est ouverte qu'aux 2 participants et seulement quand l'entretien est
`CONFIRME` / `EN_COURS`. Par défaut elle est accessible dès la confirmation (pratique pour tester).
En production, mettre `VISIO_FENETRE_STRICTE=True` dans `.env` : ouverture 15 min avant le début.

## Règles à connaître pour ne rien casser

1. **Profils automatiques** : `CandidatProfile` / `RecruteurProfile` sont créés tout seuls à la création
   du compte. `CandidatProfile.objects.create(user=u, ...)` reste permis (il met à jour le profil existant).
2. **Entretien** : le champ s'appelle `debut` (l'ancien nom `date_prevue` marche encore en lecture/écriture
   Python mais pas dans `.filter()`), le statut `planifie` est devenu `confirme`.
3. **Notifications** : toujours `notifier(destinataire, titre, message, lien=...)` (jamais `Notification.objects.create`).
4. **Après chaque `git pull`** : `pip install -r requirements.txt` puis `python manage.py migrate`.
5. Ne jamais pousser `.env`, `db.sqlite3`, `media/`, `private_media/` (déjà dans `.gitignore`).

## Visioconférence : comment ça marche

Le navigateur de chaque participant ouvre un WebSocket vers Django (`/ws/entretien/<uuid>/`) pour
échanger la « signalisation » WebRTC (SDP, ICE) ; la vidéo et le son passent ensuite **directement de
navigateur à navigateur**. Le recruteur peut enregistrer (MediaRecorder) : le candidat voit un
bandeau d'information, le fichier est envoyé dans `private_media/` (aucune URL publique) et seul le
recruteur de l'offre peut le revoir.

- Réseau d'entreprise très restrictif : ajouter un serveur TURN dans la constante `ICE_SERVERS` de `static/js/visio.js`.
- Plusieurs processus en production : remplacer `InMemoryChannelLayer` par `channels_redis` (`CHANNEL_LAYERS`).

## Pour la production

- PostgreSQL à la place de SQLite, `DJANGO_DEBUG=False`, vraie `DJANGO_SECRET_KEY`, HTTPS (obligatoire pour la caméra hors localhost).
- Vrais e-mails / SMS : voir `.env.example` (Gmail, Twilio).
- Le module IA (`candidatures/ai/`) est volontairement « par règles » : seules ces fonctions sont à remplacer par un vrai modèle.
