"""
Évaluation des réponses d'un candidat et génération de la note transmise au
recruteur.

Implémentation actuelle : un scoring par règles (longueur des réponses +
recouvrement lexical avec les compétences/description de l'offre), 100%
local et sans dépendance externe, pour que le projet tourne "out of the box"
sans clé d'API ni téléchargement de modèle.

=> C'EST ICI que vous brancherez un vrai modèle pré-entraîné plus tard
   (ex : embeddings `sentence-transformers` pour une similarité sémantique
   question/réponse, ou un LLM qui note et justifie chaque réponse). Gardez
   la même signature `evaluate(candidature) -> dict` avec les clés
   `note_globale`, `resume`, `details`, et le reste de l'application (vues,
   templates, tableau de bord recruteur) n'a rien à changer.

Exemple d'intégration future avec des embeddings :

    from sentence_transformers import SentenceTransformer, util
    model = SentenceTransformer("all-MiniLM-L6-v2")

    def evaluate(candidature):
        competences_text = candidature.offre.competences_requises
        scores = []
        for reponse in candidature.reponses.all():
            emb_reponse = model.encode(reponse.texte, convert_to_tensor=True)
            emb_competences = model.encode(competences_text, convert_to_tensor=True)
            similarite = util.cos_sim(emb_reponse, emb_competences).item()
            scores.append(similarite)
        note = sum(scores) / len(scores) * 100
        ...
"""

import re

# Longueur de réponse (en mots) en dessous de laquelle on considère la
# réponse trop pauvre, et au-dessus de laquelle on la considère complète.
MOTS_MIN = 8
MOTS_CIBLE = 40


def _mots(texte: str) -> list[str]:
    return re.findall(r"\w+", texte.lower(), flags=re.UNICODE)


def _score_longueur(reponse_texte: str) -> float:
    """Score 0-10 selon la richesse (longueur) de la réponse."""
    nb_mots = len(_mots(reponse_texte))
    if nb_mots == 0:
        return 0.0
    score = min(nb_mots, MOTS_CIBLE) / MOTS_CIBLE * 10
    if nb_mots < MOTS_MIN:
        score *= 0.5
    return round(score, 2)


def _score_pertinence(reponse_texte: str, competences: list[str], description: str) -> float:
    """Score 0-10 selon le recouvrement lexical avec les compétences/description de l'offre."""
    mots_reponse = set(_mots(reponse_texte))
    mots_reference = set()
    for c in competences:
        mots_reference.update(_mots(c))
    mots_reference.update(_mots(description))

    if not mots_reference or not mots_reponse:
        return 5.0  # score neutre si rien à comparer

    intersection = mots_reponse & mots_reference
    ratio = len(intersection) / max(len(mots_reference), 1)
    return round(min(ratio * 25, 10), 2)  # mise à l'échelle empirique sur 10


def evaluate(candidature) -> dict:
    """
    Évalue toutes les réponses d'une candidature et retourne :
        {
            "note_globale": Decimal/float (0-100),
            "resume": str,
            "details": {
                "competences_techniques": float (0-10),
                "communication": float (0-10),
                "motivation": float (0-10),
                "par_question": [{"question": str, "score": float}, ...],
            },
        }
    `candidature` est une instance de `candidatures.models.Candidature`,
    avec ses réponses déjà enregistrées (`candidature.reponses`).
    """
    offre = candidature.offre
    competences = offre.liste_competences
    reponses = list(candidature.reponses.select_related("question").all())

    if not reponses:
        return {
            "note_globale": 0,
            "resume": "Aucune réponse n'a été fournie par le candidat.",
            "details": {},
        }

    par_question = []
    scores_pertinence = []
    scores_longueur = []

    for reponse in reponses:
        s_long = _score_longueur(reponse.texte)
        s_pert = _score_pertinence(reponse.texte, competences, offre.description)
        score_moyen = round((s_long + s_pert) / 2, 2)

        scores_longueur.append(s_long)
        scores_pertinence.append(s_pert)
        par_question.append(
            {"question": reponse.question.texte, "score": score_moyen}
        )

    note_technique = round(sum(scores_pertinence) / len(scores_pertinence), 2)
    note_communication = round(sum(scores_longueur) / len(scores_longueur), 2)
    # Les 2 dernières réponses du questionnaire sont les questions de motivation
    # (voir question_generator.py) : on leur donne un poids légèrement supérieur
    # dans le sous-score "motivation".
    note_motivation = round(
        sum(q["score"] for q in par_question[-2:]) / max(len(par_question[-2:]), 1), 2
    )

    note_globale = round(
        (note_technique * 0.5 + note_communication * 0.25 + note_motivation * 0.25) * 10, 2
    )

    if note_globale >= 70:
        appreciation = "démontre une bonne maîtrise des compétences attendues et une motivation claire"
        recommandation = "À considérer en priorité pour un entretien"
    elif note_globale >= 45:
        appreciation = "présente un profil correct mais avec des réponses parfois générales"
        recommandation = "Profil à considérer, un entretien permettrait d'affiner l'évaluation"
    else:
        appreciation = "a fourni des réponses peu développées ou peu en lien avec les compétences requises"
        recommandation = "Profil à examiner avec attention avant toute décision"

    resume = (
        f"Le candidat {appreciation} pour le poste de {offre.titre}. "
        f"{recommandation}. (Évaluation automatique indicative — la décision finale revient au recruteur.)"
    )

    return {
        "note_globale": note_globale,
        "resume": resume,
        "details": {
            "competences_techniques": note_technique,
            "communication": note_communication,
            "motivation": note_motivation,
            "par_question": par_question,
        },
    }
