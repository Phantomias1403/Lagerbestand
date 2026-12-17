from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from . import models


@admin.register(models.User)
class UserAdmin(DjangoUserAdmin):
    fieldsets = DjangoUserAdmin.fieldsets + (
        ('Profil', {'fields': ('display_name', 'gender', 'bio', 'profile_image')}),
    )
    list_display = ['username', 'email', 'is_active', 'is_staff', 'is_superuser']


