from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import CandidatProfile, RecruteurProfile, User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ("username", "email", "first_name", "last_name", "user_type", "email_verifie", "telephone_verifie", "is_staff")
    list_filter = ("user_type", "email_verifie", "telephone_verifie", "is_staff", "is_superuser", "is_active")
    fieldsets = UserAdmin.fieldsets + (
        ("Type de profil", {"fields": ("user_type",)}),
        ("Vérifications", {"fields": ("email_verifie", "telephone", "telephone_verifie")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Type de profil", {"fields": ("user_type", "email", "email_verifie")}),
    )
    actions = ["marquer_email_verifie"]

    @admin.action(description="Marquer l'e-mail comme vérifié")
    def marquer_email_verifie(self, request, queryset):
        queryset.update(email_verifie=True)


@admin.register(CandidatProfile)
class CandidatProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "formation")
    search_fields = ("user__username", "user__email", "competences")


@admin.register(RecruteurProfile)
class RecruteurProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "entreprise", "secteur")
    search_fields = ("entreprise", "user__username")
