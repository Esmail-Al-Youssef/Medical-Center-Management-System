from django.contrib import admin
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase

from .admin import UserAdmin
from .forms import StaffCreationForm, StaffUpdateForm
from .models import UserRole

User = get_user_model()


class UserManagerRoleTests(TestCase):
    def test_create_superuser_forces_admin_role_and_privileges(self):
        user = User.objects.create_superuser(
            username="root_admin", email="root@example.test",
            password="Strong-Test-Password-123!", is_staff=False,
            is_superuser=False, is_active=False,
        )
        self.assertEqual(user.role, UserRole.ADMIN)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_active)
        self.assertTrue(user.check_password("Strong-Test-Password-123!"))

    def test_create_superuser_rejects_non_admin_role(self):
        with self.assertRaises(ValueError):
            User.objects.create_superuser(
                username="bad_admin", email="bad@example.test",
                password="Strong-Test-Password-123!", role=UserRole.DOCTOR,
            )

    def test_regular_user_requires_explicit_role(self):
        with self.assertRaises(ValueError):
            User.objects.create_user(
                username="no_role", password="Strong-Test-Password-123!"
            )

    def test_regular_user_cannot_become_superuser_by_default(self):
        user = User.objects.create_user(
            username="ordinary", password="Strong-Test-Password-123!",
            role=UserRole.RECEPTIONIST,
        )
        self.assertEqual(user.role, UserRole.RECEPTIONIST)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_invalid_regular_user_role_is_rejected(self):
        with self.assertRaises(ValueError):
            User.objects.create_user(
                username="invalid_role", password="Strong-Test-Password-123!",
                role="ROOT_EVERYTHING",
            )

    def test_django_admin_add_form_contains_role_and_password_fields(self):
        model_admin = UserAdmin(User, admin.site)
        request = RequestFactory().get("/admin/accounts/user/add/")
        request.user = User.objects.create_superuser(
            username="admin_form_owner", email="admin-form@example.test",
            password="Strong-Test-Password-123!",
        )
        form_class = model_admin.get_form(request=request, obj=None)
        self.assertTrue(issubclass(form_class, StaffCreationForm))
        self.assertIn("role", form_class.base_fields)
        self.assertIn("first_name", form_class.base_fields)
        self.assertIn("last_name", form_class.base_fields)
        self.assertIn("email", form_class.base_fields)
        self.assertIn("password1", form_class.base_fields)
        self.assertIn("password2", form_class.base_fields)
        form = form_class(data={
            "username": "admin_site_created", "first_name": "Admin", "last_name": "Role",
            "email": "admin-site-created@example.test", "phone_number": "555",
            "role": UserRole.RECEPTIONIST, "password1": "Strong-Test-Password-123!",
            "password2": "Strong-Test-Password-123!",
        })
        self.assertTrue(form.is_valid(), form.errors)
        created = form.save()
        self.assertEqual(created.role, UserRole.RECEPTIONIST)
        self.assertFalse(created.is_staff)
        self.assertFalse(created.is_superuser)

    def test_django_admin_add_form_creates_user_with_explicit_role(self):
        form = StaffCreationForm(data={
            "username": "admin_created_doctor",
            "first_name": "Test",
            "last_name": "Doctor",
            "email": "doctor@example.test",
            "phone_number": "123456789",
            "role": UserRole.DOCTOR,
            "password1": "Strong-Test-Password-123!",
            "password2": "Strong-Test-Password-123!",
        })
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        self.assertEqual(user.role, UserRole.DOCTOR)
        self.assertFalse(user.is_superuser)


    def test_regular_user_rejects_explicit_django_staff_privilege(self):
        with self.assertRaises(ValueError):
            User.objects.create_user(
                username="staff_escalation", password="Strong-Test-Password-123!",
                role=UserRole.DOCTOR, is_staff=True,
            )

    def test_regular_user_rejects_explicit_superuser_privilege(self):
        with self.assertRaises(ValueError):
            User.objects.create_user(
                username="superuser_escalation", password="Strong-Test-Password-123!",
                role=UserRole.DOCTOR, is_superuser=True,
            )

    def test_application_admin_role_does_not_grant_django_staff_flags(self):
        user = User.objects.create_user(
            username="application_admin_only", password="Strong-Test-Password-123!",
            role=UserRole.ADMIN,
        )
        self.assertEqual(user.role, UserRole.ADMIN)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_doctor_and_receptionist_roles_are_explicit_and_unprivileged(self):
        doctor = User.objects.create_user(
            username="doctor_role", password="Strong-Test-Password-123!", role=UserRole.DOCTOR
        )
        receptionist = User.objects.create_user(
            username="reception_role", password="Strong-Test-Password-123!", role=UserRole.RECEPTIONIST
        )
        for user in (doctor, receptionist):
            self.assertFalse(user.is_staff)
            self.assertFalse(user.is_superuser)

    def test_admin_form_blocks_admin_role_for_unprivileged_staff_actor(self):
        actor = User.objects.create_user(
            username="limited_admin_site", password="Strong-Test-Password-123!", role=UserRole.DOCTOR
        )
        actor.is_staff = True
        actor.save(update_fields=["is_staff"])
        model_admin = UserAdmin(User, admin.site)
        request = RequestFactory().get("/admin/accounts/user/add/")
        request.user = actor
        form_class = model_admin.get_form(request=request, obj=None)
        form = form_class()
        self.assertNotIn(UserRole.ADMIN, {value for value, _label in form.fields["role"].choices})
        self.assertNotIn("is_staff", {field for _title, opts in model_admin.get_fieldsets(request) for field in opts.get("fields", ())})
        self.assertNotIn("is_superuser", {field for _title, opts in model_admin.get_fieldsets(request) for field in opts.get("fields", ())})

    def test_django_admin_edit_form_updates_user_without_granting_django_privileges(self):
        actor = User.objects.create_user(
            username="admin_edit_actor", password="Strong-Test-Password-123!", role=UserRole.ADMIN
        )
        actor.is_staff = True
        actor.save(update_fields=["is_staff"])
        target = User.objects.create_user(
            username="admin_edit_target", password="Strong-Test-Password-123!", role=UserRole.DOCTOR
        )
        model_admin = UserAdmin(User, admin.site)
        request = RequestFactory().get(f"/admin/accounts/user/{target.pk}/change/")
        request.user = actor
        form_class = model_admin.get_form(request=request, obj=target)
        form = form_class(data={
            "username": target.username, "first_name": "Edited", "last_name": "User",
            "email": target.email, "phone_number": "555123", "role": UserRole.NURSE,
            "is_active": "on", "date_joined_0": "2026-01-01", "date_joined_1": "00:00:00",
        }, instance=target)
        self.assertTrue(form.is_valid(), form.errors)
        updated = form.save()
        self.assertEqual(updated.role, UserRole.NURSE)
        self.assertFalse(updated.is_superuser)
        self.assertFalse(updated.is_staff)

    def test_admin_role_is_never_offered_single_system_admin(self):
        actor = User.objects.create_user(
            username="application_admin_actor", password="Strong-Test-Password-123!", role=UserRole.ADMIN
        )
        actor.is_staff = True
        actor.save(update_fields=["is_staff"])
        model_admin = UserAdmin(User, admin.site)
        request = RequestFactory().get("/admin/accounts/user/add/")
        request.user = actor
        form_class = model_admin.get_form(request=request, obj=None)
        form = form_class()
        self.assertNotIn(UserRole.ADMIN, {value for value, _label in form.fields["role"].choices})


    def test_staff_creation_form_requires_authorized_actor_for_admin_role(self):
        form = StaffCreationForm(data={
            "username": "no_actor_admin", "first_name": "No", "last_name": "Actor",
            "email": "no-actor-admin@example.test", "phone_number": "123",
            "role": UserRole.ADMIN, "password1": "Strong-Test-Password-123!",
            "password2": "Strong-Test-Password-123!",
        })
        self.assertFalse(form.is_valid())
        self.assertIn("role", form.errors)

    def test_staff_creation_form_blocks_admin_role_for_unprivileged_actor(self):
        actor = User.objects.create_user(
            username="form_doctor_actor", password="Strong-Test-Password-123!", role=UserRole.DOCTOR
        )
        form = StaffCreationForm(data={
            "username": "attempt_admin_role", "first_name": "Test", "last_name": "Admin",
            "email": "attempt-admin@example.test", "phone_number": "123",
            "role": UserRole.ADMIN, "password1": "Strong-Test-Password-123!",
            "password2": "Strong-Test-Password-123!",
        }, actor=actor)
        self.assertFalse(form.is_valid())
        self.assertIn("role", form.errors)

    def test_staff_update_form_blocks_admin_role_for_unprivileged_actor(self):
        actor = User.objects.create_user(
            username="update_doctor_actor", password="Strong-Test-Password-123!", role=UserRole.DOCTOR
        )
        target = User.objects.create_user(
            username="update_target", password="Strong-Test-Password-123!", role=UserRole.NURSE
        )
        form = StaffUpdateForm(instance=target, data={
            "username": target.username, "first_name": target.first_name,
            "last_name": target.last_name, "email": target.email,
            "phone_number": target.phone_number, "role": UserRole.ADMIN, "is_active": "on", "date_joined_0": "2026-01-01", "date_joined_1": "00:00:00",
        }, actor=actor)
        self.assertFalse(form.is_valid())
        self.assertIn("role", form.errors)

    def test_non_admin_admin_site_actor_cannot_edit_application_admin_target(self):
        actor = User.objects.create_user(
            username="non_admin_staff", password="Strong-Test-Password-123!", role=UserRole.DOCTOR
        )
        actor.is_staff = True
        actor.save(update_fields=["is_staff"])
        target = User.objects.create_user(
            username="protected_app_admin", password="Strong-Test-Password-123!", role=UserRole.ADMIN
        )
        model_admin = UserAdmin(User, admin.site)
        request = RequestFactory().get("/admin/accounts/user/")
        request.user = actor
        self.assertFalse(model_admin.has_change_permission(request, target))
