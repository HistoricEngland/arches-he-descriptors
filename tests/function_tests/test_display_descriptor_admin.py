"""Tests for the Django admin form that edits graph descriptor configs.

Run from the project root:

    python manage.py test tests.function_tests.test_display_descriptor_admin --settings=tests.test_settings

When running inside the Docker application container:

    python manage.py test tests.function_tests.test_display_descriptor_admin --settings=tests.test_settings_for_docker

The graph dropdown query and the graph-based field normalisation are patched,
so these tests exercise the form's own logic: section storage, validation and
error reporting.
"""

import json
import uuid
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase

from arches_he_descriptors.admin import DisplayDescriptorGraphConfigAdminForm
from arches_he_descriptors.models import DisplayDescriptorGraphConfig

GRAPH_ID = uuid.UUID("33333333-3333-4333-8333-333333333333")

NAME_YAML = 'fields:\n  - Name\ndisplay_descriptor_rules:\n  - rule:\n      - name: Name\n    format: "{Name}"'
DESCRIPTION_YAML = 'fields: []\ndisplay_descriptor_rules:\n  - format: "No description"'
POPUP_YAML = 'fields: []\ndisplay_descriptor_rules:\n  - format: "No popup"'
BROKEN_FORMAT_YAML = 'fields:\n  - Name\ndisplay_descriptor_rules:\n  - rule:\n      - name: Name\n    format: "{0} {Name}"'


class AdminFormTestCase(TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        graph_model = patch("arches_he_descriptors.admin.GraphModel").start()
        graphs = [SimpleNamespace(graphid=GRAPH_ID, name="Monument")]
        graph_model.objects.filter.return_value.exclude.return_value.order_by.return_value.only.return_value = graphs

        self.normalize = patch(
            "arches_he_descriptors.admin.normalize_config_yaml_for_graph",
            side_effect=lambda yaml_config, graph_id: yaml_config,
        ).start()

    def form(self, instance=None, graph_id=GRAPH_ID, **sections):
        data = {
            "graph_id": str(graph_id),
            "yaml_config_display_name": sections.get("display_name", ""),
            "yaml_config_display_description": sections.get("display_description", ""),
            "yaml_config_map_popup": sections.get("map_popup", ""),
        }
        return DisplayDescriptorGraphConfigAdminForm(data=data, instance=instance)

    def stored(self, *sections):
        return DisplayDescriptorGraphConfig.objects.create(graph_id=GRAPH_ID, yaml_config=json.dumps(dict(sections)))


class SavingSectionsTests(AdminFormTestCase):
    def test_sections_are_saved_as_json_and_graph_id_as_uuid(self):
        form = self.form(display_name=NAME_YAML, map_popup=POPUP_YAML)
        self.assertTrue(form.is_valid(), form.errors)
        instance = form.save()

        self.assertEqual(instance.graph_id, GRAPH_ID)
        self.assertEqual(json.loads(instance.yaml_config), {"display_name": NAME_YAML, "map_popup": POPUP_YAML})

    def test_saved_yaml_keeps_the_authors_formatting(self):
        commented = "# Preferred name first\n" + NAME_YAML
        form = self.form(display_name=commented)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(json.loads(form.save().yaml_config)["display_name"], commented)

    def test_editing_replaces_changed_sections_and_removes_blank_ones(self):
        instance = self.stored(("display_name", NAME_YAML), ("map_popup", POPUP_YAML))
        edited_name = NAME_YAML.replace('"{Name}"', '"Name: {Name}"')

        form = self.form(instance=instance, display_name=edited_name, display_description=DESCRIPTION_YAML)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()

        instance.refresh_from_db()
        self.assertEqual(
            json.loads(instance.yaml_config),
            {"display_name": edited_name, "display_description": DESCRIPTION_YAML},
        )

    def test_saving_with_every_section_blank_stores_an_empty_config(self):
        instance = self.stored(("display_name", NAME_YAML))
        form = self.form(instance=instance)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()

        instance.refresh_from_db()
        self.assertEqual(instance.yaml_config, "")

    def test_each_section_is_normalised_against_the_selected_graph(self):
        form = self.form(display_name=NAME_YAML, map_popup=POPUP_YAML)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(
            sorted(call.args for call in self.normalize.call_args_list), sorted([(NAME_YAML, GRAPH_ID), (POPUP_YAML, GRAPH_ID)])
        )


class LoadingSectionsTests(AdminFormTestCase):
    def test_stored_sections_populate_their_tabs(self):
        instance = self.stored(("display_name", NAME_YAML), ("map_popup", POPUP_YAML))
        form = DisplayDescriptorGraphConfigAdminForm(instance=instance)

        self.assertEqual(form.initial["graph_id"], str(GRAPH_ID))
        self.assertEqual(form.initial["yaml_config_display_name"], NAME_YAML)
        self.assertEqual(form.initial["yaml_config_map_popup"], POPUP_YAML)
        self.assertNotIn("yaml_config_display_description", form.initial)

    def test_legacy_single_section_yaml_populates_the_display_name_tab(self):
        instance = DisplayDescriptorGraphConfig.objects.create(graph_id=GRAPH_ID, yaml_config=NAME_YAML)
        form = DisplayDescriptorGraphConfigAdminForm(instance=instance)

        self.assertEqual(form.initial["yaml_config_display_name"], NAME_YAML)
        self.assertNotIn("yaml_config_map_popup", form.initial)

    def test_saving_a_legacy_config_converts_it_to_json_sections(self):
        instance = DisplayDescriptorGraphConfig.objects.create(graph_id=GRAPH_ID, yaml_config=NAME_YAML)
        form = self.form(instance=instance, display_name=NAME_YAML, map_popup=POPUP_YAML)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()

        instance.refresh_from_db()
        self.assertEqual(json.loads(instance.yaml_config), {"display_name": NAME_YAML, "map_popup": POPUP_YAML})


class ValidationTests(AdminFormTestCase):
    def assert_section_error(self, form, section, fragment):
        self.assertFalse(form.is_valid())
        field = f"yaml_config_{section}"
        self.assertIn(field, form.errors)
        self.assertIn(fragment, " ".join(form.errors[field]))

    def test_broken_format_string_is_refused_and_nothing_is_saved(self):
        form = self.form(display_name=BROKEN_FORMAT_YAML)
        self.assert_section_error(form, "display_name", "Invalid format string")
        self.assertIn("positional placeholder '{0}'", " ".join(form.errors["yaml_config_display_name"]))
        self.assertFalse(DisplayDescriptorGraphConfig.objects.exists())

    def test_unknown_operation_is_refused(self):
        yaml_config = NAME_YAML.replace("      - name: Name\n", "      - name: Name\n        operations: [shout]\n")
        self.assert_section_error(self.form(display_name=yaml_config), "display_name", "Invalid operation type: 'shout'")

    def test_invalid_yaml_is_refused(self):
        self.assert_section_error(self.form(map_popup="fields: [\n"), "map_popup", "Invalid YAML")

    def test_only_the_broken_section_reports_an_error(self):
        form = self.form(display_name=NAME_YAML, map_popup=BROKEN_FORMAT_YAML)
        self.assert_section_error(form, "map_popup", "Invalid format string")
        self.assertNotIn("yaml_config_display_name", form.errors)

    def test_refused_edit_leaves_the_stored_config_unchanged(self):
        instance = self.stored(("display_name", NAME_YAML))
        form = self.form(instance=instance, display_name=BROKEN_FORMAT_YAML)
        self.assertFalse(form.is_valid())

        instance.refresh_from_db()
        self.assertEqual(json.loads(instance.yaml_config), {"display_name": NAME_YAML})

    def test_duplicate_widget_labels_are_explained_and_shown_to_the_author(self):
        # The normaliser brackets ambiguous card labels with "**" lines,
        # which leaves the YAML unparseable until the author picks one.
        ambiguous = "fields:\n  **\n  - name: Name  # c_name: Name | a\n  - name: Name  # c_name: Name | b\n  **\n"
        self.normalize.side_effect = lambda yaml_config, graph_id: ambiguous

        form = self.form(display_name="fields:\n  - c_name: Name\n")
        self.assert_section_error(form, "display_name", "duplicate widget labels")
        self.assertEqual(form.data["yaml_config_display_name"], ambiguous)

    def test_unknown_graph_is_refused(self):
        form = self.form(graph_id=uuid.uuid4(), display_name=NAME_YAML)
        self.assertFalse(form.is_valid())
        self.assertIn("graph_id", form.errors)
