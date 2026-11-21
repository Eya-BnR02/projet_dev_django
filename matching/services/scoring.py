"""
Calcul du score de matching entre le texte d'un candidat et une offre.

Score global (0-100) = poids_semantique * similarité de texte
                     + poids_competences * part des compétences requises retrouvées

* Similarité de texte : par défaut TF-IDF + cosinus (scikit-learn), 100 % local,
  sans modèle à télécharger. Pour une vraie similarité sémantique (synonymes,
  français/anglais mélangés), mettre MATCHING_BACKEND = "sbert" dans settings.py
  (nécessite `pip install sentence-transformers`).
* Compétences : recherche des compétences listées dans l'offre, sans tenir
  compte de la casse ni des accents, avec quelques alias (js/javascript...).

Réglages optionnels dans settings.py (valeurs par défaut entre parenthèses) :
    MATCHING_BACKEND          ("tfidf" ou "sbert")
    MATCHING_WEIGHT_SEMANTIC  (0.6)
    MATCHING_WEIGHT_SKILLS    (0.4)
    MATCHING_SEMANTIC_CAP     (0.45 pour tfidf, 0.75 pour sbert) : similarité brute
                               à partir de laquelle on considère le texte comme
                               "très proche" (score sémantique = 100). À calibrer
                               sur quelques vrais CV.
"""

import re
import unicodedata
from dataclasses import dataclass, field

from django.conf import settings

# Groupes de formulations équivalentes (déjà normalisées : minuscules, sans accents).
GROUPES_ALIAS = [
    {"js", "javascript"},
    {"ts", "typescript"},
    {"py", "python"},
    {"ml", "machine learning", "apprentissage automatique"},
    {"dl", "deep learning", "apprentissage profond"},
    {"ia", "ai", "intelligence artificielle"},
    {"nlp", "traitement du langage naturel"},
    {"postgres", "postgresql"},
    {"sklearn", "scikit-learn", "scikit learn"},
    {"cv", "computer vision", "vision par ordinateur"},
]

# Mots vides français très courants (normalisés), en plus de l'anglais de scikit-learn.
MOTS_VIDES_FR = [
    "le", "la", "les", "un", "une", "des", "du", "de", "d", "l", "et", "ou", "en",
    "a", "au", "aux", "pour", "par", "sur", "dans", "avec", "sans", "est", "sont",
    "etre", "avoir", "que", "qui", "quoi", "dont", "ce", "cet", "cette", "ces",
    "se", "sa", "son", "ses", "leur", "leurs", "vous", "nous", "je", "il", "elle",
    "ils", "elles", "on", "ne", "pas", "plus", "tres", "ainsi", "afin", "chez",
]


def normaliser(texte: str) -> str:
    """Minuscules + suppression des accents."""
    decompose = unicodedata.normalize("NFKD", (texte or "").lower())
    return "".join(c for c in decompose if not unicodedata.combining(c))


@dataclass
class ResultatMatching:
    score: float
    score_semantique: float
    score_competences: float | None
    details: dict = field(default_factory=dict)


# --- Compétences -----------------------------------------------------------------


def _variantes(competence: str) -> set[str]:
    base = normaliser(competence).strip()
    variantes = {base}
    for groupe in GROUPES_ALIAS:
        if base in groupe:
            variantes |= groupe
    return {v for v in variantes if v}


def _competence_presente(competence: str, texte_normalise: str) -> bool:
    for variante in _variantes(competence):
        # Frontières personnalisées pour gérer "c++", "c#", "node.js" :
        # "c" ne doit pas être trouvé dans "c++" ni dans "cloud".
        motif = r"(?<![\w+#])" + re.escape(variante) + r"(?![\w+#])"
        if re.search(motif, texte_normalise):
            return True
    return False


def analyser_competences(competences_requises: list[str], texte_candidat: str):
    """Retourne (trouvées, manquantes) parmi les compétences requises."""
    texte = normaliser(texte_candidat)
    trouvees, manquantes = [], []
    for competence in competences_requises:
        (trouvees if _competence_presente(competence, texte) else manquantes).append(
            competence
        )
    return trouvees, manquantes


# --- Similarité de texte ---------------------------------------------------------


def _similarite_tfidf(texte_candidat: str, texte_offre: str, corpus: list[str]) -> float:
    from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

    vectoriseur = TfidfVectorizer(
        preprocessor=normaliser,
        ngram_range=(1, 2),
        sublinear_tf=True,
        stop_words=sorted(set(MOTS_VIDES_FR) | set(ENGLISH_STOP_WORDS)),
    )
    # Le corpus (autres offres) sert à estimer quels mots sont discriminants.
    matrice = vectoriseur.fit_transform([texte_offre, texte_candidat] + corpus)
    # Les lignes sont normalisées en L2 : le produit scalaire est le cosinus.
    return float(matrice[0].multiply(matrice[1]).sum())


_modele_sbert = None


def _similarite_sbert(texte_candidat: str, texte_offre: str, corpus: list[str]) -> float:
    global _modele_sbert
    from sentence_transformers import SentenceTransformer, util

    if _modele_sbert is None:
        _modele_sbert = SentenceTransformer(
            "paraphrase-multilingual-MiniLM-L12-v2"  # multilingue : FR + EN
        )
    emb = _modele_sbert.encode([texte_offre, texte_candidat], convert_to_tensor=True)
    return max(0.0, float(util.cos_sim(emb[0], emb[1])))


def _backend() -> str:
    return getattr(settings, "MATCHING_BACKEND", "tfidf")


def _plafond_semantique() -> float:
    defaut = 0.75 if _backend() == "sbert" else 0.45
    return float(getattr(settings, "MATCHING_SEMANTIC_CAP", defaut))


# --- Score global ----------------------------------------------------------------


def calculer_matching(
    texte_candidat: str,
    texte_offre: str,
    competences_requises: list[str],
    corpus: list[str] | None = None,
) -> ResultatMatching:
    """Calcule le score de matching d'un candidat pour une offre."""
    corpus = corpus or []
    trouvees, manquantes = analyser_competences(competences_requises, texte_candidat)

    if not texte_candidat.strip():
        brut = 0.0
    elif _backend() == "sbert":
        brut = _similarite_sbert(texte_candidat, texte_offre, corpus)
    else:
        brut = _similarite_tfidf(texte_candidat, texte_offre, corpus)

    score_semantique = min(brut / _plafond_semantique(), 1.0) * 100

    if competences_requises:
        score_competences = len(trouvees) / len(competences_requises) * 100
        poids_sem = float(getattr(settings, "MATCHING_WEIGHT_SEMANTIC", 0.6))
        poids_comp = float(getattr(settings, "MATCHING_WEIGHT_SKILLS", 0.4))
        total = poids_sem + poids_comp
        score = (poids_sem * score_semantique + poids_comp * score_competences) / total
    else:
        # L'offre ne liste aucune compétence : on ne se base que sur le texte.
        score_competences = None
        score = score_semantique

    return ResultatMatching(
        score=round(score, 2),
        score_semantique=round(score_semantique, 2),
        score_competences=None if score_competences is None else round(score_competences, 2),
        details={
            "competences_trouvees": trouvees,
            "competences_manquantes": manquantes,
            "similarite_brute": round(brut, 4),
            "methode": _backend(),
        },
    )
