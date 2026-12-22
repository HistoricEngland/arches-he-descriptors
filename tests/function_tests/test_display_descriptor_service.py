"""Tests for the display descriptor service.

Run from the project root:

    python manage.py test tests.function_tests.test_display_descriptor_service --settings=tests.test_settings

When running inside the Docker application container:

    python manage.py test tests.function_tests.test_display_descriptor_service --settings=tests.test_settings_for_docker
"""

import json
from unittest.mock import patch

from django.test import SimpleTestCase

from arches_he_descriptors.display_descriptor.service import (
    DisplayDescriptorService,
    get_display_descriptor_service,
)


class DisplayDescriptorServiceTests(SimpleTestCase):
    def setUp(self):
        self.service = DisplayDescriptorService()

    def test_load_config_from_yaml_normalizes_fields_filters_and_operations(self):
        config = self.service.load_config_from_yaml(
            """
fields:
  - name: Monument Name
    alias: Name
    subfields:
      - name: Name Use Type
        alias: Use Type
display_descriptor_rules:
  - rule:
      - name: Name
        field_filters:
          Use Type: Primary|Original
        operations:
          - type: titlecase
    format: "{Name}"
"""
        )

        self.assertEqual(config.fields[0].name, "Name")
        self.assertEqual(config.fields[0].graph_name, "Monument Name")
        self.assertEqual(config.fields[0].subfields[0].name, "Name Use Type")
        self.assertEqual(config.fields[0].subfields[0].alias, "Use Type")
        self.assertEqual(
            config.display_descriptor_rules[0].rule[0].field_filters,
            {"Use Type": ["Primary|Original"]},
        )
        self.assertEqual(
            config.display_descriptor_rules[0].rule[0].operations[0].type,
            "titlecase",
        )

    def test_load_config_from_json_accepts_string_fields(self):
        config = self.service.load_config_from_json(
            json.dumps(
                {
                    "fields": ["Name"],
                    "display_descriptor_rules": [
                        {
                            "rule": [{"name": "Name"}],
                            "format": "Place: {Name}",
                        }
                    ],
                }
            )
        )

        self.assertEqual(config.fields[0].name, "Name")
        self.assertEqual(config.fields[0].graph_name, "Name")

    def test_load_config_from_dict_and_render_with_inline_config(self):
        config_data = {
            "fields": ["Name"],
            "display_descriptor_rules": [
                {
                    "rule": [{"name": "Name", "operations": ["titlecase"]}],
                    "format": "Site: {Name}",
                }
            ],
        }

        config = self.service.load_config_from_dict(config_data)
        result = self.service.render_with_config({"Name": "old chapel"}, config_data)

        self.assertEqual(config.display_descriptor_rules[0].format, "Site: {Name}")
        self.assertEqual(result, "Site: Old Chapel")

    def test_invalid_yaml_and_json_are_reported(self):
        with self.assertRaisesRegex(ValueError, "Invalid YAML"):
            self.service.load_config_from_yaml("fields: [")

        with self.assertRaisesRegex(ValueError, "Invalid JSON"):
            self.service.load_config_from_json("{")

    def test_config_must_deserialize_to_object(self):
        with self.assertRaisesRegex(ValueError, "must deserialize to an object"):
            self.service.load_config_from_yaml("- Name")

    def test_unknown_operation_is_rejected_while_loading_config(self):
        with self.assertRaisesRegex(ValueError, "Invalid operation type: 'not-real'"):
            self.service.load_config_from_dict(
                {
                    "display_descriptor_rules": [
                        {
                            "rule": [
                                {
                                    "name": "Name",
                                    "operations": ["not-real"],
                                }
                            ],
                            "format": "{Name}",
                        }
                    ]
                }
            )


class ServiceStatelessnessTests(SimpleTestCase):
    """The shared service instance must hold no per-request state."""

    @staticmethod
    def config(format_string):
        return {"fields": ["Name"], "display_descriptor_rules": [{"rule": [{"name": "Name"}], "format": format_string}]}

    def test_no_call_leaves_state_on_the_service(self):
        service = DisplayDescriptorService()
        service.render_with_config({"Name": "Old Chapel"}, self.config("{Name}"))
        service.render_with_parsed_config({"Name": "Old Chapel"}, service.load_config_from_dict(self.config("{Name}")))
        # Stand in for the graph and node lookups; a config with no fields
        # then queries no tiles, so no database is needed.
        with (
            patch.object(DisplayDescriptorService, "_get_resource_graph_id", return_value="graph"),
            patch.object(DisplayDescriptorService, "_resolve_nodes_for_configured_fields", return_value={}),
        ):
            service.get_resource_data(
                "resource",
                config_data={"fields": [], "display_descriptor_rules": [{"format": "Fixed"}]},
                return_config=True,
            )
        self.assertEqual(vars(service), {})

    def test_shared_instance_renders_each_config_independently(self):
        service = get_display_descriptor_service()
        resource = {"Name": "Old Chapel"}
        results = [
            service.render_with_config(resource, self.config("A: {Name}")),
            service.render_with_config(resource, self.config("B: {Name}")),
            service.render_with_parsed_config(resource, service.load_config_from_dict(self.config("A: {Name}"))),
        ]
        self.assertEqual(results, ["A: Old Chapel", "B: Old Chapel", "A: Old Chapel"])

    def test_resolving_nodes_requires_a_config(self):
        with self.assertRaises(TypeError):
            DisplayDescriptorService()._resolve_nodes_for_configured_fields("resource")
