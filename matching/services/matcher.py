"""Calcul et stockage des `MatchScore` (couche entre les modèles et le scoring)."""

from offres.models import Offre

from ..models import MatchScore
from .cv_text import texte_candidat, texte_offre
from .scoring import calculer_matching

TAILLE_CORPUS = 200  # nombre maximal d'autres offres utilisées pour le TF-IDF


def _corpus_autres_offres(offre) -> list[str]:
    autres = Offre.objects.exclude(pk=offre.pk).order_by("-date_publication")[:TAILLE_CORPUS]
    return [texte_offre(o) for o in autres]


def calculer_et_enregistrer(candidat, offre) -> MatchScore:
    """Calcule le score (candidat, offre) et le crée ou le met à jour."""
    texte, cv_utilise = texte_candidat(candidat)
    resultat = calculer_matching(
        texte_candidat=texte,
        texte_offre=texte_offre(offre),
        competences_requises=offre.liste_competences,
        corpus=_corpus_autres_offres(offre),
    )
    resultat.details["cv_utilise"] = cv_utilise

    match, _ = MatchScore.objects.update_or_create(
        candidat=candidat,
        offre=offre,
        defaults={
            "score": resultat.score,
            "score_semantique": resultat.score_semantique,
            "score_competences": resultat.score_competences,
            "details": resultat.details,
        },
    )
    return match


def obtenir_ou_calculer(candidat, offre) -> MatchScore:
    """Retourne le score déjà enregistré, ou le calcule s'il n'existe pas encore."""
    try:
        return MatchScore.objects.get(candidat=candidat, offre=offre)
    except MatchScore.DoesNotExist:
        return calculer_et_enregistrer(candidat, offre)


def recalculer_pour_candidat(candidat) -> int:
    """Recalcule tous les scores existants d'un candidat (ex. après changement de CV)."""
    offres = Offre.objects.filter(match_scores__candidat=candidat)
    for offre in offres:
        calculer_et_enregistrer(candidat, offre)
    return offres.count()
