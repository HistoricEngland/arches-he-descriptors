from django.db import migrations


def register_function(apps, schema_editor):
    Function = apps.get_model("models", "Function")
    Function.objects.using(schema_editor.connection.alias).get_or_create(
        functionid="60000000-0000-0000-0000-000000000003",
        defaults={
            "name": "Arches HE Descriptors",
            "functiontype": "primarydescriptors",
            "modulename": "arches_he_descriptors.py",
            "description": "Generates resource display names, descriptions and map popups using graph-specific YAML rules",
            "defaultconfig": {
                "module": "arches_he_descriptors.functions.arches_he_descriptors",
                "class_name": "ArchesHEDescriptors",
                "descriptor_types": {
                    "name": {
                        "nodegroup_id": "",
                        "string_template": "",
                        "show_prn": False,
                    },
                    "description": {
                        "nodegroup_id": "",
                        "string_template": "",
                    },
                    "map_popup": {
                        "nodegroup_id": "",
                        "string_template": "",
                    },
                },
                "triggering_nodegroups": [],
            },
            "classname": "ArchesHEDescriptors",
            "component": "views/components/functions/arches-he-descriptors",
        },
    )


def unregister_function(apps, schema_editor):
    Function = apps.get_model("models", "Function")
    Function.objects.using(schema_editor.connection.alias).filter(functionid="60000000-0000-0000-0000-000000000003").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("arches_he_descriptors", "0001_initial"),
        ("models", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(register_function, unregister_function),
    ]
