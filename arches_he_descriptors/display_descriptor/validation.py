"""Save-time validation of display descriptor configurations.

The engine treats a format-string mistake as a failed rule block, so a typo
would otherwise go unnoticed until descriptors fall back to a later block or
to "Undefined". Validating when a config is saved reports the mistake to its
author instead.
"""

from string import Formatter
from typing import Any, Dict, List, Optional, Set

from .schema import DisplayDescriptorConfig

_CONVERSIONS = {None, "r", "s", "a"}


def validate_config_yaml(yaml_config: str) -> DisplayDescriptorConfig:
    """Parse and validate one descriptor section's YAML.

    Returns the parsed config. Raises ValueError describing every problem found.
    """
    from .service import DisplayDescriptorService

    return _parse_and_validate(DisplayDescriptorService().load_config_from_yaml, yaml_config)


def validate_config_data(config_data: Dict[str, Any]) -> DisplayDescriptorConfig:
    """Like validate_config_yaml, for a config that is already a dictionary."""
    from .service import DisplayDescriptorService

    if not isinstance(config_data, dict):
        raise ValueError("Display descriptor config must be an object")
    return _parse_and_validate(DisplayDescriptorService().load_config_from_dict, config_data)


def _parse_and_validate(parse, raw) -> DisplayDescriptorConfig:
    # The parser reports bad YAML and unknown operation types as ValueError;
    # turn its other structural failures into ValueError too.
    try:
        config = parse(raw)
    except KeyError as exc:
        raise ValueError(f"Invalid display descriptor config: missing required key {exc}")
    except (TypeError, AttributeError) as exc:
        raise ValueError(f"Invalid display descriptor config: {exc}")

    validate_format_strings(config)
    return config


def validate_format_strings(config: DisplayDescriptorConfig) -> None:
    """Check every format string in the config can be rendered.

    A block's format may name its rules and the subfields (and subfield
    aliases) of any field its rules select. A rule's format_when_present and
    format_when_default may only name that rule.
    """
    errors: List[str] = []

    for block_number, block in enumerate(config.display_descriptor_rules, start=1):
        rule_names = [rule.name for rule in block.rule]
        block_names = set(rule_names) | _subfield_names_for(config, rule_names)

        for rule in block.rule:
            for attribute in ("format_when_present", "format_when_default"):
                template = getattr(rule, attribute)
                if template is None:
                    continue
                for problem in _template_problems(template, {rule.name}, own_rule=rule.name):
                    errors.append(f"Rule block {block_number}, rule '{rule.name}', {attribute} {template!r}: {problem}")

        for problem in _template_problems(block.format, block_names):
            errors.append(f"Rule block {block_number}, format {block.format!r}: {problem}")

    if errors:
        raise ValueError("Invalid format string. " + " ".join(f"{error}." for error in errors))


def _subfield_names_for(config: DisplayDescriptorConfig, rule_names: List[str]) -> Set[str]:
    names: Set[str] = set()
    for field_def in config.fields:
        if field_def.name not in rule_names:
            continue
        for subfield_def in field_def.subfields:
            names.add(subfield_def.name)
            if subfield_def.alias:
                names.add(subfield_def.alias)
    return names


def _template_problems(template: Any, available: Set[str], own_rule: Optional[str] = None) -> List[str]:
    if not isinstance(template, str):
        return ["must be text"]

    try:
        parsed = list(Formatter().parse(template))
    except ValueError as exc:
        return [f"{exc} (write a literal brace as '{{{{' or '}}}}')"]

    problems: List[str] = []
    for _, field_name, format_spec, conversion in parsed:
        if field_name is None:
            continue
        if field_name == "" or field_name.isdigit():
            problems.append(f"positional placeholder '{{{field_name}}}' is not supported; use a rule name")
            continue
        if "." in field_name or "[" in field_name:
            problems.append(f"placeholder '{{{field_name}}}' uses '.' or '[', which is not supported")
            continue
        if format_spec and ("{" in format_spec or "}" in format_spec):
            problems.append(f"placeholder '{{{field_name}}}' has a nested placeholder in its format spec")
        if conversion not in _CONVERSIONS:
            problems.append(f"placeholder '{{{field_name}}}' has an unknown conversion '!{conversion}'")
        if field_name not in available:
            if own_rule is not None:
                problems.append(f"'{{{field_name}}}' is not available here; only '{{{own_rule}}}' can be used")
            else:
                known = ", ".join(sorted(available)) or "none"
                problems.append(f"'{{{field_name}}}' is not a rule or subfield in this block (available: {known})")
    return problems
