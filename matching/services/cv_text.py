"""Construction du texte d'un candidat (CV PDF + champs du profil)."""

import logging

MAX_CARACTERES_CV = 20000

logger = logging.getLogger(__name__)


def extraire_texte_cv(profil) -> str:
    """
    Extrait le texte du CV PDF d'un `CandidatProfile`.

    Retourne une chaîne vide si le CV est absent, illisible ou s'il s'agit d'un
    PDF scanné (image sans couche texte) : le matching retombe alors sur les
    champs texte du profil.
    """
    if profil is None or not profil.cv:
        return ""
    try:
        from pypdf import PdfReader

        with profil.cv.open("rb") as fichier:
            lecteur = PdfReader(fichier)
            morceaux = []
            for page in lecteur.pages:
                morceaux.append(page.extract_text() or "")
                if sum(len(m) for m in morceaux) >= MAX_CARACTERES_CV:
                    break
        return "\n".join(morceaux)[:MAX_CARACTERES_CV]
    except Exception:  # fichier manquant, PDF corrompu ou chiffré...
        logger.warning("Lecture du CV impossible pour %s", profil, exc_info=True)
        return ""


def _profil_candidat(user):
    return getattr(user, "candidat_profile", None)


def texte_candidat(user) -> tuple[str, bool]:
    """
    Retourne (texte, cv_utilise) : le texte complet décrivant le candidat et
    un booléen indiquant si le CV PDF a pu être lu.
    """
    profil = _profil_candidat(user)
    if profil is None:
        return "", False

    texte_cv = extraire_texte_cv(profil)
    parties = [texte_cv, profil.bio, profil.competences, profil.formation]
    return "\n".join(p for p in parties if p).strip(), bool(texte_cv.strip())


def texte_offre(offre) -> str:
    """Texte décrivant une offre (titre + description + compétences requises)."""
    return "\n".join(
        p for p in [offre.titre, offre.description, offre.competences_requises] if p
    ).strip()
