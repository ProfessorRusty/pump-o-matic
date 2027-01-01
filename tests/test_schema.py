"""Property tests for the agent settings schema."""
import configparser

from hypothesis import given, settings, strategies as st

from pumpomatic.agent.schema import FIELDS
from pumpomatic.agent.settings import DEFAULT_INI

_parser = configparser.ConfigParser()
_parser.read_string(DEFAULT_INI)
INI_KEYS = [(s, k) for s in _parser.sections() for k in _parser[s]]
SCHEMA_NAMES = [f.name for f in FIELDS]


# Feature: agent-web-ui, Property 1: Schema covers every INI key
# **Validates: Requirements 2.1, 2.3, 11.1**
@settings(max_examples=100)
@given(st.sampled_from(INI_KEYS))
def test_every_ini_key_has_exactly_one_described_field(section_key):
    section, key = section_key
    matches = [f for f in FIELDS if f.section == section and f.key == key]
    assert len(matches) == 1
    assert matches[0].label.strip()
    assert matches[0].help.strip()


# Feature: agent-web-ui, Property 1: Schema covers every INI key
# **Validates: Requirements 2.1, 2.3, 11.1**
@settings(max_examples=100)
@given(st.sampled_from(FIELDS))
def test_no_schema_field_is_absent_from_default_ini(field):
    assert _parser.has_option(field.section, field.key)
    assert SCHEMA_NAMES.count(field.name) == 1
