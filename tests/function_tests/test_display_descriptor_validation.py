"""Tests for save-time validation of display descriptor configs.

Run from the project root:

    python manage.py test tests.function_tests.test_display_descriptor_validation --settings=tests.test_settings

When running inside the Docker application container:

    python manage.py test tests.function_tests.test_display_descriptor_validation --settings=tests.test_settings_for_docker
"""

import re
from pathlib import Path

from django.test import SimpleTestCase

from arches_he_descriptors.display_descriptor.validation import (
    validate_config_data,
    validate_config_yaml,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]

FIELDS = """
fields:
  - name: Monument Name
    alias: Name
    subfields:
      - name: Monument Name Use Type
        alias: NameUse
  - name: Primary Reference Number
    alias: PRN
"""


def config(rules_yaml):
    return FIELDS + "display_descriptor_rules:\n" + rules_yaml


class FormatStringValidationTests(SimpleTestCase):
    def assert_rejected(self, yaml_config, *fragments):
        with self.assertRaises(ValueError) as caught:
            validate_config_yaml(yaml_config)
        message = str(caught.exception)
        self.assertIn("Invalid format string", message)
        for fragment in fragments:
            self.assertIn(fragment, message)

    def test_valid_config_is_accepted(self):
        parsed = validate_config_yaml(
            config(
                """
  - rule:
      - name: PRN
        format_when_present: "[{PRN}]"
        format_when_default: "({PRN})"
        default: ""
      - name: Name
        field_filters:
          NameUse: "Primary|FIRST"
    format: "{PRN} {Name} ({Monument Name Use Type}, {NameUse}) {{literal}} {Name:>5} {Name!r}"
  - format: "Unknown monument"
"""
            )
        )
        self.assertEqual(len(parsed.display_descriptor_rules), 2)

    def test_block_format_problems_are_rejected(self):
        cases = {
            "{Name": "expected '}'",
            "Name}": "Single '}'",
            "{0} {Name}": "positional placeholder '{0}'",
            "{} {Name}": "positional placeholder '{}'",
            "{Name.upper}": "uses '.' or '['",
            "{Name[0]}": "uses '.' or '['",
            "{Name:{PRN}}": "nested placeholder",
            "{Name!x}": "unknown conversion '!x'",
            "{Other}": "'{Other}' is not a rule or subfield in this block",
        }
        for template, fragment in cases.items():
            with self.subTest(template=template):
                self.assert_rejected(config(f'  - rule:\n      - name: Name\n    format: "{template}"\n'), "Rule block 1", fragment)

    def test_subfields_are_only_available_when_their_field_is_a_rule(self):
        self.assert_rejected(
            config('  - rule:\n      - name: PRN\n    format: "{PRN} {NameUse}"\n'),
            "'{NameUse}' is not a rule or subfield",
        )

    def test_rule_format_may_only_use_its_own_rule(self):
        self.assert_rejected(
            config('  - rule:\n      - name: PRN\n      - name: Name\n        format_when_present: "{Name} {PRN}"\n    format: "{Name}"\n'),
            "rule 'Name', format_when_present",
            "only '{Name}' can be used",
        )

    def test_every_problem_is_reported_with_its_block_number(self):
        self.assert_rejected(
            config('  - format: "fine"\n  - rule:\n      - name: Name\n        format_when_default: "{0}"\n    format: "{Missing}"\n'),
            "Rule block 2, rule 'Name', format_when_default",
            "Rule block 2, format '{Missing}'",
        )


class StructuralValidationTests(SimpleTestCase):
    def test_structural_mistakes_raise_value_error(self):
        cases = {
            "unknown operation": config('  - rule:\n      - name: Name\n        operations: [shout]\n    format: "{Name}"\n'),
            "unknown operation option": config(
                '  - rule:\n      - name: Name\n        operations:\n          - type: trim\n            loudness: 11\n    format: "{Name}"\n'
            ),
            "rule without a name": config('  - rule:\n      - required: true\n    format: "x"\n'),
            "invalid YAML": "fields: [\n",
            "not an object": "- just a list\n",
        }
        for label, yaml_config in cases.items():
            with self.subTest(label), self.assertRaises(ValueError):
                validate_config_yaml(yaml_config)

    def test_config_data_must_be_an_object(self):
        with self.assertRaises(ValueError):
            validate_config_data(["not", "an", "object"])

    def test_config_data_is_validated_like_yaml(self):
        with self.assertRaises(ValueError):
            validate_config_data({"fields": ["Name"], "display_descriptor_rules": [{"rule": [{"name": "Name"}], "format": "{0}"}]})


class DocumentedExamplesTests(SimpleTestCase):
    """Every complete config example in the docs must pass save-time validation."""

    def test_documented_examples_validate(self):
        documents = [PROJECT_ROOT / "README.md", *sorted((PROJECT_ROOT / "docs").glob("*.md"))]
        checked = 0
        for document in documents:
            for number, block in enumerate(re.findall(r"```ya?ml\n(.*?)```", document.read_text(), re.S), start=1):
                if "display_descriptor_rules" not in block:
                    continue
                with self.subTest(document=document.name, yaml_block=number):
                    validate_config_yaml(block)
                    checked += 1
        self.assertGreater(checked, 0)
