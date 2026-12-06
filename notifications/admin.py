from django.contrib import admin

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("titre", "destinataire", "type", "envoyer_a", "lue", "par_email", "email_envoye")
    list_filter = ("type", "lue", "par_email")
    search_fields = ("titre", "message", "destinataire__username", "cle")
    date_hierarchy = "envoyer_a"
