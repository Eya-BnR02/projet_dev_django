"""
Logique métier du réseau social. Les vues restent minces : tout ce qui crée / modifie des données
ou envoie une notification passe par ici (donc c'est testable sans navigateur).

Toutes les notifications passent par `notifications.services.notifier()` (type « Réseau social »).
Une notification n'est jamais répétée pour la même action (clé unique) : aimer, retirer son j'aime,
ré-aimer ne spamme pas l'auteur.
"""

import re

from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.db.models import Count, Exists, IntegerField, OuterRef, Prefetch, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.urls import reverse
from django.utils import timezone

from accounts.models import RecruteurProfile, User
from notifications.models import Notification
from notifications.services import notifier

from .models import Amitie, Commentaire, Like, Publication, SuiviEntreprise

# @identifiant dans un commentaire. Pas de correspondance dans une adresse e-mail (a@b.com)
# et le point final d'une phrase (« bravo @sara. ») n'est pas inclus dans l'identifiant.
MENTION_RE = re.compile(r"(?<![\w@])@([\w.+-]*\w)")

NB_COMMENTAIRES_APERCU = 2


class ReseauError(Exception):
    """Erreur « métier » dont le message peut être montré tel quel à l'utilisateur."""


# --------------------------------------------------------------------------- utilitaires


def est_membre(user):
    """Candidat ou recruteur actif. Les comptes administrateur ne participent pas au réseau."""
    return (
        user.is_authenticated and user.is_active and not user.is_superuser
        and user.user_type in (User.UserType.CANDIDAT, User.UserType.RECRUTEUR)
    )


def nom_affiche(user):
    return user.get_full_name() or user.username


def nom_entreprise(user):
    try:
        return user.recruteur_profile.entreprise
    except ObjectDoesNotExist:
        return nom_affiche(user)


def _extrait(texte, longueur=80):
    texte = " ".join((texte or "").split())
    return texte if len(texte) <= longueur else texte[: longueur - 1] + "…"


def _notifier(destinataire, titre, message="", lien="", cle=""):
    """Notification « réseau social » ; ne fait rien si cette même notification existe déjà."""
    if cle and Notification.objects.filter(destinataire=destinataire, cle=cle).exists():
        return None
    return notifier(
        destinataire, titre, message=message, lien=lien, type=Notification.Type.SOCIAL, cle=cle
    )


def lien_profil(user):
    return reverse("reseau:profil", args=[user.username])


# --------------------------------------------------------------------------- amis


def amis_ids(user):
    """Identifiants de tous les amis de `user` (amitiés acceptées, dans les deux sens)."""
    paires = (
        Amitie.objects.filter(statut=Amitie.Statut.ACCEPTEE)
        .filter(Q(demandeur=user) | Q(destinataire=user))
        .values_list("demandeur_id", "destinataire_id")
    )
    return {b if a == user.pk else a for a, b in paires}


def amis(user):
    return User.objects.filter(pk__in=amis_ids(user), is_active=True).order_by(
        "first_name", "last_name", "username"
    )


def relation(user, autre):
    """État entre deux membres, vu depuis `user` : 'soi' | 'ami' | 'envoyee' | 'recue' | 'aucune'."""
    if user.pk == autre.pk:
        return "soi", None
    amitie = Amitie.objects.filter(
        Q(demandeur=user, destinataire=autre) | Q(demandeur=autre, destinataire=user)
    ).first()
    if amitie is None:
        return "aucune", None
    if amitie.statut == Amitie.Statut.ACCEPTEE:
        return "ami", amitie
    return ("envoyee" if amitie.demandeur_id == user.pk else "recue"), amitie


def relations(user):
    """Toutes les relations de `user` d'un coup : {id_autre: (état, amitié)} (évite N requêtes)."""
    resultat = {}
    for amitie in Amitie.objects.filter(Q(demandeur=user) | Q(destinataire=user)):
        if amitie.statut == Amitie.Statut.ACCEPTEE:
            etat = "ami"
        else:
            etat = "envoyee" if amitie.demandeur_id == user.pk else "recue"
        resultat[amitie.destinataire_id if amitie.demandeur_id == user.pk else amitie.demandeur_id] = (etat, amitie)
    return resultat


def demander_ami(user, cible):
    """
    Envoie une demande d'ami. Retourne (résultat, amitié) avec résultat dans :
    'envoyee' | 'deja_envoyee' | 'deja_amis' | 'acceptee' (la personne nous avait déjà demandé : on accepte).
    """
    if user.pk == cible.pk:
        raise ReseauError("Vous ne pouvez pas vous ajouter vous-même.")
    if not est_membre(user) or not est_membre(cible):
        raise ReseauError("Ce compte ne peut pas recevoir de demande d'ami.")
    etat, amitie = relation(user, cible)
    if etat == "ami":
        return "deja_amis", amitie
    if etat == "envoyee":
        return "deja_envoyee", amitie
    if etat == "recue":
        accepter_ami(user, amitie)
        return "acceptee", amitie
    amitie, cree = Amitie.objects.get_or_create(demandeur=user, destinataire=cible)
    if cree:
        _notifier(
            cible, f"{nom_affiche(user)} vous a envoyé une demande d'ami",
            lien=reverse("reseau:amis"), cle=f"reseau:demande:{amitie.pk}",
        )
    return "envoyee", amitie


def accepter_ami(user, amitie):
    if amitie.destinataire_id != user.pk:
        raise ReseauError("Seule la personne qui reçoit la demande peut l'accepter.")
    if amitie.statut == Amitie.Statut.ACCEPTEE:
        return amitie
    amitie.statut = Amitie.Statut.ACCEPTEE
    amitie.repondu_le = timezone.now()
    amitie.save(update_fields=["statut", "repondu_le"])
    _notifier(
        amitie.demandeur, f"{nom_affiche(user)} a accepté votre demande d'ami",
        lien=lien_profil(user), cle=f"reseau:accepte:{amitie.pk}",
    )
    return amitie


def retirer_relation(user, amitie):
    """Refuser une demande reçue, annuler une demande envoyée ou retirer un ami. Retourne l'état d'avant."""
    if user.pk not in (amitie.demandeur_id, amitie.destinataire_id):
        raise ReseauError("Cette relation ne vous concerne pas.")
    if amitie.statut == Amitie.Statut.ACCEPTEE:
        avant = "ami"
    else:
        avant = "envoyee" if amitie.demandeur_id == user.pk else "recue"
    amitie.delete()
    return avant


# --------------------------------------------------------------------------- suivi d'entreprises


def basculer_suivi(user, entreprise):
    """Suivre / ne plus suivre une entreprise (`RecruteurProfile`). Retourne True si on la suit désormais."""
    if not est_membre(user):
        raise ReseauError("Ce compte ne peut pas suivre d'entreprise.")
    if entreprise.user_id == user.pk:
        raise ReseauError("Vous ne pouvez pas suivre votre propre entreprise.")
    suivi = SuiviEntreprise.objects.filter(abonne=user, entreprise=entreprise).first()
    if suivi:
        suivi.delete()
        return False
    SuiviEntreprise.objects.get_or_create(abonne=user, entreprise=entreprise)
    _notifier(
        entreprise.user, f"{nom_affiche(user)} suit désormais {entreprise.entreprise}",
        lien=lien_profil(user), cle=f"reseau:suivi:{entreprise.pk}:{user.pk}",
    )
    return True


def _notifier_abonnes(publication, titre, message=""):
    """Prévient les abonnés de l'entreprise de l'auteur (si l'auteur est un recruteur)."""
    try:
        entreprise = publication.auteur.recruteur_profile
    except ObjectDoesNotExist:
        return 0
    nb = 0
    for suivi in SuiviEntreprise.objects.filter(entreprise=entreprise).select_related("abonne"):
        if suivi.abonne_id == publication.auteur_id:
            continue
        envoyee = _notifier(
            suivi.abonne, titre, message=message, lien=publication.get_absolute_url(),
            cle=f"reseau:pub:{publication.pk}:{suivi.abonne_id}",
        )
        nb += 1 if envoyee else 0
    return nb


# --------------------------------------------------------------------------- publications


@transaction.atomic
def publier(auteur, contenu="", image=None, identifies=()):
    """Crée une publication. Seuls les AMIS de l'auteur peuvent être identifiés (les autres sont ignorés)."""
    if not est_membre(auteur):
        raise ReseauError("Ce compte ne peut pas publier.")
    publication = Publication(auteur=auteur, contenu=(contenu or "").strip())
    if image:
        publication.image = image
    publication.full_clean()
    publication.save()

    permis = amis_ids(auteur)
    tags = [u for u in identifies if u.pk in permis]
    publication.identifies.set(tags)
    for ami in tags:
        _notifier(
            ami, f"{nom_affiche(auteur)} vous a identifié(e) dans une publication",
            message=_extrait(publication.contenu), lien=publication.get_absolute_url(),
            cle=f"reseau:tag:{publication.pk}:{ami.pk}",
        )
    if auteur.is_recruteur:
        _notifier_abonnes(
            publication, f"{nom_entreprise(auteur)} a partagé une actualité",
            _extrait(publication.contenu),
        )
    return publication


def publier_offre(offre):
    """Publication AUTOMATIQUE quand un recruteur publie une offre (appelée par signals.py)."""
    recruteur = offre.recruteur
    if not est_membre(recruteur):
        return None
    details = " · ".join(x for x in (offre.get_type_contrat_display(), offre.localisation) if x)
    publication = Publication.objects.create(
        auteur=recruteur, offre=offre,
        contenu=f"📢 Nouvelle offre : {offre.titre}" + (f" ({details})" if details else ""),
    )
    _notifier_abonnes(
        publication, f"{nom_entreprise(recruteur)} a publié une nouvelle offre", offre.titre,
    )
    return publication


def peut_supprimer_publication(user, publication):
    return user.is_authenticated and (publication.auteur_id == user.pk or user.is_admin)


def peut_supprimer_commentaire(user, commentaire):
    return user.is_authenticated and (
        commentaire.auteur_id == user.pk
        or commentaire.publication.auteur_id == user.pk
        or user.is_admin
    )


# --------------------------------------------------------------------------- likes et commentaires


def basculer_like(user, publication):
    """J'aime / je n'aime plus. Retourne (aime: bool, nombre_de_likes: int)."""
    if not est_membre(user):
        raise ReseauError("Ce compte ne peut pas aimer de publication.")
    like = Like.objects.filter(publication=publication, utilisateur=user).first()
    if like:
        like.delete()
        aime = False
    else:
        Like.objects.get_or_create(publication=publication, utilisateur=user)
        aime = True
        if publication.auteur_id != user.pk:
            _notifier(
                publication.auteur, f"{nom_affiche(user)} a aimé votre publication",
                message=_extrait(publication.contenu), lien=publication.get_absolute_url(),
                cle=f"reseau:like:{publication.pk}:{user.pk}",
            )
    return aime, publication.likes.count()


def extraire_mentions(texte, auteur):
    """Les AMIS de `auteur` cités par @identifiant dans `texte` (les autres @mots restent du texte)."""
    par_identifiant = {u.username.lower(): u for u in amis(auteur)}
    trouves = {}
    for m in MENTION_RE.finditer(texte or ""):
        ami = par_identifiant.get(m.group(1).lower())
        if ami:
            trouves[ami.pk] = ami
    return list(trouves.values())


@transaction.atomic
def commenter(user, publication, contenu):
    if not est_membre(user):
        raise ReseauError("Ce compte ne peut pas commenter.")
    contenu = (contenu or "").strip()
    if not contenu:
        raise ReseauError("Le commentaire est vide.")
    commentaire = Commentaire(publication=publication, auteur=user, contenu=contenu)
    commentaire.full_clean()  # 1000 caractères maximum
    commentaire.save()
    mentions = extraire_mentions(contenu, user)
    commentaire.identifies.set(mentions)
    lien = f"{publication.get_absolute_url()}#commentaire-{commentaire.pk}"

    deja_prevenus = set()
    if publication.auteur_id != user.pk:
        _notifier(
            publication.auteur, f"{nom_affiche(user)} a commenté votre publication",
            message=_extrait(contenu), lien=lien, cle=f"reseau:commentaire:{commentaire.pk}",
        )
        deja_prevenus.add(publication.auteur_id)
    for ami in mentions:
        if ami.pk in deja_prevenus:
            continue
        _notifier(
            ami, f"{nom_affiche(user)} vous a mentionné(e) dans un commentaire",
            message=_extrait(contenu), lien=lien, cle=f"reseau:mention:{commentaire.pk}:{ami.pk}",
        )
    return commentaire


# --------------------------------------------------------------------------- requêtes pour les pages


def _compte(modele, **filtre):
    """Sous-requête « nombre de lignes liées » (évite les jointures multiples et le DISTINCT)."""
    return Coalesce(
        Subquery(
            modele.objects.filter(publication=OuterRef("pk")).order_by()
            .values("publication").annotate(c=Count("pk")).values("c"),
            output_field=IntegerField(),
        ),
        Value(0),
    )


def publications_annotees(user, queryset=None):
    """Publications prêtes à afficher : auteur, compteurs, « j'aime déjà », amis identifiés, derniers commentaires."""
    if queryset is None:
        queryset = Publication.objects.all()
    return (
        queryset.select_related("auteur", "auteur__recruteur_profile", "auteur__candidat_profile", "offre")
        .prefetch_related(
            "identifies",
            Prefetch(
                "commentaires",
                queryset=Commentaire.objects.select_related("auteur").prefetch_related("identifies")
                .order_by("-cree_le", "-id")[:NB_COMMENTAIRES_APERCU],
                to_attr="apercu_commentaires",
            ),
        )
        .annotate(
            nb_likes=_compte(Like),
            nb_commentaires=_compte(Commentaire),
            a_aime=Exists(Like.objects.filter(publication=OuterRef("pk"), utilisateur=user)),
        )
    )


def preparer_pour_affichage(publications):
    """Remet les aperçus de commentaires dans l'ordre chronologique (ils sont chargés du plus récent au plus ancien)."""
    liste = list(publications)
    for publication in liste:
        publication.apercu_commentaires = list(reversed(publication.apercu_commentaires))
    return liste


def fil_reseau(user):
    """Mon réseau : mes publications, celles de mes amis, des entreprises que je suis, et celles où l'on m'identifie."""
    entreprises_suivies = SuiviEntreprise.objects.filter(abonne=user).values("entreprise__user_id")
    identifie = Publication.identifies.through.objects.filter(
        publication_id=OuterRef("pk"), user_id=user.pk
    )
    base = Publication.objects.filter(
        Q(auteur=user) | Q(auteur_id__in=amis_ids(user)) | Q(auteur_id__in=entreprises_suivies) | Exists(identifie)
    )
    return publications_annotees(user, base)


def fil_decouvrir(user):
    """Toutes les publications des membres (le réseau est ouvert aux membres connectés)."""
    return publications_annotees(user, Publication.objects.filter(auteur__is_active=True))


def membres_visibles():
    return User.objects.filter(
        is_active=True, is_superuser=False,
        user_type__in=[User.UserType.CANDIDAT, User.UserType.RECRUTEUR],
    )


def suggestions_entreprises(user, nombre=3):
    deja = SuiviEntreprise.objects.filter(abonne=user).values("entreprise_id")
    return (
        RecruteurProfile.objects.filter(user__is_active=True, user__is_superuser=False)
        .exclude(user=user).exclude(pk__in=deja)
        .annotate(nb_abonnes=Count("abonnes"))
        .select_related("user").order_by("-nb_abonnes", "entreprise")[:nombre]
    )


def suggestions_personnes(user, nombre=3):
    deja = relations(user).keys()
    return (
        membres_visibles().exclude(pk=user.pk).exclude(pk__in=list(deja))
        .select_related("recruteur_profile").order_by("-date_joined")[:nombre]
    )


def statistiques(user):
    """Chiffres affichés sur un profil."""
    stats = {
        "nb_amis": len(amis_ids(user)),
        "nb_publications": user.publications.count(),
        "nb_suivies": user.entreprises_suivies.count(),
    }
    try:
        stats["nb_abonnes"] = user.recruteur_profile.abonnes.count()
    except ObjectDoesNotExist:
        stats["nb_abonnes"] = None
    return stats
