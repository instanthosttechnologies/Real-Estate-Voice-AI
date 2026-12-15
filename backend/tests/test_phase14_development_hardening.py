"""Offline acceptance of the targeted development hardening changes."""
import uuid
from datetime import date

import pytest
from app.services.dataset.retrieval import _evaluate_filter_condition as matches, _parse_numeric_value
from app.services.voice.session_state import SessionState
from app.services.real_estate.demo_dataset import DemoDatasetService


@pytest.mark.parametrize('cell,condition,expected', [
    (None, {'>': 5}, False), (None, {'contains': 'a'}, False),
    (None, {'==': None}, True), (None, {'==': None, '>': 5}, False),
    (100, {'unknown': 2}, False), (100, {}, False),
    (100, {'between': [1]}, False), (100, {'in': '100'}, False),
    (100, {'between': [90, 110]}, True), (100, {'>': 90, '<': 110}, True),
    ('BM-0006', {'==': 'AB-0006'}, False), ('ARM 3nm', 'Intel 3nm', False),
    ('2026-12-15', {'>': '2026-12-14'}, True), ('2026-12-15', {'<': '2026-01-01'}, False),
    ('', 'Chennai', False), ('Bangalore', 'Bangalore', True),
    ('₹1.25 crore', {'<=': 13000000}, True),
    ('ready to move', {'contains': 'ready'}, True),
])
def test_filter_safety(cell, condition, expected):
    assert matches(cell, condition) is expected


@pytest.mark.parametrize('value,expected', [
    ('₹1,25,00,000', 12500000), ('1.25 crores', 12500000), ('50 lakhs', 5000000),
    ('1e3', 1000), ('2.5m', 2500000), ('-3.5', -3.5),
    ('BM-0101', None), ('2026-12-15', None), ('ARM 3nm', None),
    (True, None), (float('inf'), None), ('1e999', None),
])
def test_complete_numeric_value(value, expected):
    assert _parse_numeric_value(value) == expected


def test_ambiguous_reference_does_not_select_arbitrary_property():
    state = SessionState(session_id='test')
    a = {'project_id': 'BM-1', 'project_name': 'Lake Heights'}
    b = {'project_id': 'BM-2', 'project_name': 'Lake Gardens'}
    state.set_search_context(criteria={}, recommended=[a,b], all_matches=[dict(a),dict(b)])
    assert state.select_property_by_id('Lake') is None
    assert state.select_property_by_id('Lake Gardens') == b
    assert state.explicitly_selected_property_id == 'BM-2'
    assert state.select_property_by_id('BM-1') == a
    assert state.select_property_by_id('') is None


def test_exact_identifier_precedes_partial_name():
    state = SessionState(session_id='test')
    a = {'project_id': 'BM-1', 'project_name': 'BM-2 Heights'}
    b = {'project_id': 'BM-2', 'project_name': 'Sun Gardens'}
    state.set_search_context(criteria={}, recommended=[a,b])
    assert state.select_property_by_id('BM-2') == b


def test_session_state_isolation():
    a, b = SessionState(session_id='a'), SessionState(session_id='b')
    a.set_recommended_properties([{'project_id':'BM-1','project_name':'Lake'}])
    assert b.select_property_by_id('BM-1') is None
    assert b.selected_property is None


def test_workbook_chennai_villa_inventory():
    dataset = DemoDatasetService.get_instance()
    assert dataset.is_loaded
    assert {x['project_id'] for x in dataset.search_properties(city='Chennai',property_type='villa',limit=200)} == {'BM-0101','BM-0106','BM-0111','BM-0116'}
