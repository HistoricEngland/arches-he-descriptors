"""Access-control tests for the display descriptor HTTP API.

Run from the project root:

    python manage.py test tests.function_tests.test_display_descriptor_views --settings=tests.test_settings

When running inside the Docker application container:

    python manage.py test tests.function_tests.test_display_descriptor_views --settings=tests.test_settings_for_docker

The Arches permission helpers are patched so each test exercises one rule of
the views' access policy rather than Arches' permission framework itself.
"""

import json
import uuid
from unittest.mock import Mock, patch

from django.test import RequestFactory, TestCase

from arches_he_descriptors.display_descriptor import views
from arches_he_descriptors.models import DisplayDescriptorGraphConfig

RESOURCE_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
GRAPH_ID = uuid.UUID("22222222-2222-4222-8222-222222222222")

VIEWS = "arches_he_descriptors.display_descriptor.views"


def make_user(has_change_perm=False):
    user = Mock()
    user.has_perm.side_effect = lambda perm: has_change_perm and perm == views.CONFIG_CHANGE_PERMISSION
    return user


class AccessControlTestCase(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def patch_permissions(self, is_author=False, can_read=True):
        """Patch the Arches helpers; can_read may be True, False or None (not found)."""
        group_patch = patch(f"{VIEWS}.group_required", return_value=is_author)
        read_patch = patch(f"{VIEWS}.user_can_read_resource", return_value=can_read)
        self.group_required = group_patch.start()
        self.user_can_read_resource = read_patch.start()
        self.addCleanup(group_patch.stop)
        self.addCleanup(read_patch.stop)

    def call(self, view, method, path, user, body=None, **kwargs):
        if body is None:
            request = getattr(self.factory, method)(path)
        else:
            request = getattr(self.factory, method)(path, data=json.dumps(body), content_type="application/json")
        request.user = user
        return view(request, **kwargs)

    def assert_forbidden(self, response):
        self.assertEqual(response.status_code, 403)
        self.assertIn("error", json.loads(response.content))


class ConfigAuthorCheckTests(AccessControlTestCase):
    def test_graph_editor_group_is_author(self):
        self.patch_permissions(is_author=True)
        self.assertTrue(views._user_can_author_config(make_user()))
        self.group_required.assert_called_once()
        self.assertEqual(self.group_required.call_args.args[1], "Graph Editor")

    def test_admin_change_permission_is_author(self):
        self.patch_permissions(is_author=False)
        self.assertTrue(views._user_can_author_config(make_user(has_change_perm=True)))

    def test_other_users_are_not_authors(self):
        self.patch_permissions(is_author=False)
        self.assertFalse(views._user_can_author_config(make_user()))


class GraphConfigEndpointTests(AccessControlTestCase):
    path = f"/api/display-descriptor/config/{GRAPH_ID}/"

    def test_get_config_forbidden_for_non_author(self):
        self.patch_permissions(is_author=False)
        response = self.call(views.get_display_descriptor_graph_config, "get", self.path, make_user(), graph_id=GRAPH_ID)
        self.assert_forbidden(response)

    def test_get_config_allowed_for_author(self):
        self.patch_permissions(is_author=True)
        response = self.call(views.get_display_descriptor_graph_config, "get", self.path, make_user(), graph_id=GRAPH_ID)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(json.loads(response.content)["configured"])

    def test_save_section_forbidden_for_non_author(self):
        self.patch_permissions(is_author=False)
        body = {"descriptor_type": "display_name", "yaml_config": "fields: []"}
        with patch(f"{VIEWS}.merge_yaml_section") as merge:
            response = self.call(
                views.save_display_descriptor_section, "patch", self.path + "section/", make_user(), body, graph_id=GRAPH_ID
            )
        self.assert_forbidden(response)
        merge.assert_not_called()

    def test_save_section_requires_csrf(self):
        self.assertFalse(getattr(views.save_display_descriptor_section, "csrf_exempt", False))


class ResourceEndpointTests(AccessControlTestCase):
    path = f"/api/display-descriptor/{RESOURCE_ID}/"

    def get(self, query=""):
        return self.call(views.get_display_descriptor, "get", self.path + query, make_user(), resource_id=RESOURCE_ID)

    def test_plain_get_allowed_for_reader(self):
        self.patch_permissions(is_author=False, can_read=True)
        with patch(f"{VIEWS}.render_display_descriptor_for_resource", return_value="Old Church") as render:
            response = self.get()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["display_descriptor"], "Old Church")
        render.assert_called_once()

    def test_plain_get_forbidden_without_read_permission(self):
        self.patch_permissions(is_author=True, can_read=False)
        with patch(f"{VIEWS}.render_display_descriptor_for_resource") as render:
            response = self.get()
        self.assert_forbidden(response)
        render.assert_not_called()

    def test_missing_resource_returns_404(self):
        self.patch_permissions(is_author=True, can_read=None)
        response = self.get()
        self.assertEqual(response.status_code, 404)

    def test_diagnostic_get_options_require_author(self):
        self.patch_permissions(is_author=False, can_read=True)
        for query in ("?include_yaml=true", "?include_sql=true"):
            with self.subTest(query=query), patch(f"{VIEWS}.render_display_descriptor_for_resource") as render:
                response = self.get(query)
                self.assert_forbidden(response)
                render.assert_not_called()

    def test_post_forbidden_for_reader_who_is_not_author(self):
        self.patch_permissions(is_author=False, can_read=True)
        body = {"config": {"fields": ["Name"], "display_descriptor_rules": []}}
        with patch(f"{VIEWS}.DisplayDescriptorService") as service:
            response = self.call(
                views.get_display_descriptor, "post", self.path + "?descriptor_only=false", make_user(), body, resource_id=RESOURCE_ID
            )
        self.assert_forbidden(response)
        service.assert_not_called()

    def test_post_forbidden_for_author_without_read_permission(self):
        self.patch_permissions(is_author=True, can_read=False)
        with patch(f"{VIEWS}.DisplayDescriptorService") as service:
            response = self.call(views.get_display_descriptor, "post", self.path, make_user(), {}, resource_id=RESOURCE_ID)
        self.assert_forbidden(response)
        service.assert_not_called()


class PreviewEndpointTests(AccessControlTestCase):
    path = "/api/display-descriptor/preview/"
    body = {
        "resource": {"Name": "old church"},
        "config": {"fields": ["Name"], "display_descriptor_rules": [{"rule": [{"name": "Name"}], "format": "{Name}"}]},
    }

    def test_preview_forbidden_for_non_author(self):
        self.patch_permissions(is_author=False)
        response = self.call(views.preview_display_descriptor, "post", self.path, make_user(), self.body)
        self.assert_forbidden(response)

    def test_preview_allowed_for_author(self):
        self.patch_permissions(is_author=True)
        response = self.call(views.preview_display_descriptor, "post", self.path, make_user(), self.body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["display_descriptor"], "old church")


class AdminTestEndpointTests(AccessControlTestCase):
    path = "/api/display-descriptor/admin-test/"

    def body(self, resource_id=RESOURCE_ID):
        return {"resource_id": str(resource_id), "graph_id": str(GRAPH_ID), "yaml_config": "fields: []"}

    def post(self, body):
        with patch(f"{VIEWS}.DisplayDescriptorService") as service:
            response = self.call(views.test_config_for_resource, "post", self.path, make_user(), body)
        return response, service

    def test_forbidden_for_non_author(self):
        self.patch_permissions(is_author=False, can_read=True)
        response, service = self.post(self.body())
        self.assert_forbidden(response)
        service.assert_not_called()

    def test_forbidden_for_author_without_read_permission(self):
        self.patch_permissions(is_author=True, can_read=False)
        response, service = self.post(self.body())
        self.assert_forbidden(response)
        service.assert_not_called()

    def test_rejects_resource_id_that_is_not_a_uuid(self):
        self.patch_permissions(is_author=True, can_read=True)
        response, service = self.post(self.body(resource_id="not-a-uuid"))
        self.assertEqual(response.status_code, 400)
        self.user_can_read_resource.assert_not_called()
        service.assert_not_called()

    def test_allowed_for_author_who_can_read(self):
        self.patch_permissions(is_author=True, can_read=True)
        with patch(f"{VIEWS}.DisplayDescriptorService") as service:
            service.return_value.get_resource_data.return_value = {}
            service.return_value.render_with_config.return_value = "Rendered"
            response = self.call(views.test_config_for_resource, "post", self.path, make_user(), self.body())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["display_descriptor"], "Rendered")

    def test_requires_csrf(self):
        self.assertFalse(getattr(views.test_config_for_resource, "csrf_exempt", False))


class ConfigValidationEndpointTests(AccessControlTestCase):
    """Endpoints that accept a config refuse one with a broken format string."""

    BAD_YAML = 'fields:\n  - Name\ndisplay_descriptor_rules:\n  - rule:\n      - name: Name\n    format: "{0} {Name}"\n'
    GOOD_YAML = 'fields:\n  - Name\ndisplay_descriptor_rules:\n  - rule:\n      - name: Name\n    format: "{Name}"\n'

    def setUp(self):
        super().setUp()
        self.patch_permissions(is_author=True, can_read=True)
        # Normalisation looks fields up in the graph; these tests need no graph.
        normalize = patch(
            "arches_he_descriptors.display_descriptor.yaml_transform.normalize_config_yaml_for_graph",
            side_effect=lambda yaml_config, graph_id: yaml_config,
        )
        normalize.start()
        self.addCleanup(normalize.stop)

    def save_section(self, yaml_config):
        body = {"descriptor_type": "display_name", "yaml_config": yaml_config}
        path = f"/api/display-descriptor/config/{GRAPH_ID}/section/"
        return self.call(views.save_display_descriptor_section, "patch", path, make_user(), body, graph_id=GRAPH_ID)

    def test_save_section_refuses_broken_format_string(self):
        response = self.save_section(self.BAD_YAML)
        self.assertEqual(response.status_code, 400)
        self.assertIn("positional placeholder", json.loads(response.content)["error"])
        self.assertFalse(DisplayDescriptorGraphConfig.objects.filter(graph_id=GRAPH_ID).exists())

    def test_save_section_accepts_valid_config(self):
        response = self.save_section(self.GOOD_YAML)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(DisplayDescriptorGraphConfig.objects.filter(graph_id=GRAPH_ID).exists())

    def test_resource_post_refuses_broken_inline_config(self):
        body = {"config": {"fields": ["Name"], "display_descriptor_rules": [{"rule": [{"name": "Name"}], "format": "{0}"}]}}
        with patch(f"{VIEWS}.DisplayDescriptorService") as service:
            response = self.call(
                views.get_display_descriptor, "post", f"/api/display-descriptor/{RESOURCE_ID}/", make_user(), body, resource_id=RESOURCE_ID
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Invalid format string", json.loads(response.content)["error"])
        service.assert_not_called()

    def test_admin_test_reports_broken_format_string(self):
        body = {"resource_id": str(RESOURCE_ID), "graph_id": str(GRAPH_ID), "yaml_config": self.BAD_YAML}
        with patch(f"{VIEWS}.DisplayDescriptorService") as service:
            response = self.call(views.test_config_for_resource, "post", "/api/display-descriptor/admin-test/", make_user(), body)
        # admin-test reports config errors as 200 with an error field.
        self.assertEqual(response.status_code, 200)
        self.assertIn("Invalid format string", json.loads(response.content)["error"])
        service.assert_not_called()
