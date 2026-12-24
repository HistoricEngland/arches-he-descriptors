"""Tests for search indexes.

The module is named sample_index_tests.py, which does not match Django's
default test*.py discovery pattern, so pass --pattern when running the package.

Run from the project root:

    python manage.py test tests.search_indexes --pattern="*.py" --settings=tests.test_settings

When running inside the Docker application container:

    python manage.py test tests.search_indexes --pattern="*.py" --settings=tests.test_settings_for_docker
"""
