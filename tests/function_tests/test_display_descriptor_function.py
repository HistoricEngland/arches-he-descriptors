"""Tests for the ArchesHEDescriptors primary-descriptors function.

Run from the project root:

    python manage.py test tests.function_tests.test_display_descriptor_function --settings=tests.test_settings

When running inside the Docker application container:

    python manage.py test tests.function_tests.test_display_descriptor_function --settings=tests.test_settings_for_docker

Arches calls get_primary_descriptor_from_nodes(resource, config, context,
descriptor) once per language and descriptor type, with that type's config
and a {"language": ...} context, after making sure resource.descriptors has an
entry for the language. The renderer is patched so these tests exercise the
function's own decisions.
"""

import uuid
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase

from arches_he_descriptors.functions.arches_he_descriptors import ArchesHEDescriptors

RESOURCE_ID = uuid.UUID("44444444-4444-4444-8444-444444444444")
RENDER = "arches_he_descriptors.functions.arches_he_descriptors.render_display_descriptor_for_resource"
FUNCTION_LOGGER = "arches_he_descriptors.functions.arches_he_descriptors"


def make_resource(descriptors=None):
    return SimpleNamespace(resourceinstanceid=RESOURCE_ID, descriptors=descriptors or {settings.LANGUAGE_CODE: {}})


class FunctionTestCase(SimpleTestCase):
    def setUp(self):
        self.function = ArchesHEDescriptors()

    def call(self, resource=None, config=None, context=None, descriptor="name"):
        return self.function.get_primary_descriptor_from_nodes(
            resource or make_resource(),
            {"show_prn": True} if config is None else config,
            context,
            descriptor,
        )


class StoredNameTests(FunctionTestCase):
    """With show_prn explicitly False, the stored descriptor is kept."""

    def test_returns_the_stored_descriptor_without_rendering(self):
        resource = make_resource({settings.LANGUAGE_CODE: {"name": "Stored name"}})
        with patch(RENDER) as render:
            self.assertEqual(self.call(resource, config={"show_prn": False}), "Stored name")
        render.assert_not_called()

    def test_returns_none_when_nothing_is_stored(self):
        with patch(RENDER) as render:
            self.assertIsNone(self.call(config={"show_prn": False}))
        render.assert_not_called()

    def test_uses_the_language_from_the_context(self):
        resource = make_resource({settings.LANGUAGE_CODE: {"name": "Default"}, "cy": {"name": "Welsh name"}})
        self.assertEqual(self.call(resource, config={"show_prn": False}, context={"language": "cy"}), "Welsh name")

    def test_only_an_explicit_false_keeps_the_stored_descriptor(self):
        # The default config has no show_prn for description or map_popup,
        # and an enabled name has show_prn True: all of these render.
        for config in ({}, {"show_prn": True}, {"show_prn": None}):
            with self.subTest(config=config), patch(RENDER, return_value="Rendered") as render:
                self.assertEqual(self.call(config=config), "Rendered")
                render.assert_called_once()


class RenderingTests(FunctionTestCase):
    def test_renders_with_the_resource_language_and_descriptor_section(self):
        sections = {"name": "display_name", "description": "display_description", "map_popup": "map_popup"}
        for descriptor, section in sections.items():
            with self.subTest(descriptor=descriptor), patch(RENDER, return_value="Old Chapel") as render:
                self.assertEqual(self.call(descriptor=descriptor), "Old Chapel")
                render.assert_called_once_with(
                    resource_id=str(RESOURCE_ID),
                    language=settings.LANGUAGE_CODE,
                    strict_sortorder=False,
                    descriptor_type=section,
                )

    def test_renders_in_the_language_from_the_context(self):
        with patch(RENDER, return_value="Hen Gapel") as render:
            self.assertEqual(self.call(context={"language": "cy"}), "Hen Gapel")
        self.assertEqual(render.call_args.kwargs["language"], "cy")

    def test_context_without_a_language_uses_the_default(self):
        for context in (None, {}, {"language": ""}, "copy"):
            with self.subTest(context=context), patch(RENDER, return_value="x") as render:
                self.call(context=context)
                self.assertEqual(render.call_args.kwargs["language"], settings.LANGUAGE_CODE)

    def test_non_text_results_are_returned_as_text(self):
        with patch(RENDER, return_value=1234):
            self.assertEqual(self.call(), "1234")


class UndefinedFallbackTests(FunctionTestCase):
    def test_no_result_or_blank_result_is_undefined(self):
        for result in (None, "", "   "):
            with self.subTest(result=result), patch(RENDER, return_value=result):
                self.assertEqual(self.call(), "Undefined")

    def test_config_error_is_undefined_and_logged_as_a_warning(self):
        with patch(RENDER, side_effect=ValueError("Configured fields are missing from graph")):
            with self.assertLogs(FUNCTION_LOGGER, level="WARNING") as logs:
                self.assertEqual(self.call(), "Undefined")
        self.assertEqual(logs.records[0].levelname, "WARNING")
        self.assertIn(str(RESOURCE_ID), logs.output[0])
        self.assertIn("Configured fields are missing from graph", logs.output[0])

    def test_unexpected_error_is_undefined_and_logged_with_its_traceback(self):
        with patch(RENDER, side_effect=RuntimeError("database went away")):
            with self.assertLogs(FUNCTION_LOGGER, level="ERROR") as logs:
                self.assertEqual(self.call(), "Undefined")
        self.assertEqual(logs.records[0].levelname, "ERROR")
        self.assertIn(str(RESOURCE_ID), logs.output[0])
        self.assertIsNotNone(logs.records[0].exc_info)
