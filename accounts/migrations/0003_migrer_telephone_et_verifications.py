import re

from django.db import migrations


def normaliser(valeur):
    """Version autonome de accounts.telephone.normaliser_telephone (une migration ne doit pas
    dépendre du code applicatif, qui peut évoluer)."""
    v = re.sub(r"[\s.\-()]", "", valeur or "")
    if v.startswith("00"):
        v = "+" + v[2:]
    if v and not v.startswith("+"):
        if len(v) == 8:
            v = "+216" + v
        elif v.startswith("216") and len(v) == 11:
            v = "+" + v
    return v[:20]


def copier(apps, schema_editor):
    User = apps.get_model("accounts", "User")
    CandidatProfile = apps.get_model("accounts", "CandidatProfile")
    # Les comptes créés AVANT la vérification par e-mail ne doivent pas être bloqués.
    User.objects.all().update(email_verifie=True)
    User.objects.filter(is_superuser=True).update(user_type="admin")
    for profil in CandidatProfile.objects.exclude(telephone=""):
        User.objects.filter(pk=profil.user_id).update(telephone=normaliser(profil.telephone))


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_verifications_compte")]
    operations = [migrations.RunPython(copier, migrations.RunPython.noop)]
