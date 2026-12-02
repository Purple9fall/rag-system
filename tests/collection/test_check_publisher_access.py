import importlib.util
import json
from pathlib import Path
from unittest.mock import Mock


SPEC = importlib.util.spec_from_file_location(
    'check_publisher_access', Path(__file__).resolve().parents[2] / 'scripts/check_publisher_access.py'
)
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)


def test_manifest_sample_only_uses_current_journal_whitelist(tmp_path):
    manifest = tmp_path / 'documents.jsonl'
    rows = [
        {'topic_id': 'mmi_coupler', 'source_id': 'crossref', 'doi': '10.1/legacy'},
        {'topic_id': 'mmi_coupler', 'source_id': 'crossref', 'doi': '10.1/a',
         'journal_allowlisted': True, 'container_title': 'Journal A'},
        {'topic_id': 'mmi_coupler', 'source_id': 'crossref', 'doi': '10.1/b',
         'journal_allowlisted': True, 'container_title': 'Journal B'},
        {'topic_id': 'pic_fundamentals', 'source_id': 'crossref', 'doi': '10.1/a',
         'journal_allowlisted': True, 'container_title': 'Journal A'},
        {'topic_id': 'eda_automation', 'source_id': 'crossref', 'doi': '10.1/c',
         'journal_allowlisted': True, 'container_title': 'Journal C'},
    ]
    manifest.write_text('\n'.join(json.dumps(row) for row in rows))
    assert {row['doi'] for row in module.candidates(manifest, 'mmi_coupler', 10)} == {'10.1/a', '10.1/b'}
    assert {row['doi'] for row in module.candidates(manifest, None, None)} == {'10.1/a', '10.1/b', '10.1/c'}


def test_all_urls_includes_ansys_seeds_and_enabled_books(tmp_path):
    manifest = tmp_path / 'documents.jsonl'
    manifest.write_text('\n'.join(json.dumps(row) for row in [
        {'source_id': 'ansys_optics', 'topic_id': 'eda_automation', 'url': 'https://optics.ansys.com/hc/en-us/articles/123'},
        {'source_id': 'ansys_optics', 'topic_id': 'eda_automation', 'url': 'https://optics.ansys.com/hc/en-us/articles/123'},
    ]))
    config = {'manifest_file': manifest, 'sources': [
        {'id': 'ansys_optics', 'enabled': True, 'kind': 'seed_pages',
         'allowed_topics': ['eda_automation'], 'seed_urls': ['https://optics.ansys.com/hc/en-us/articles/seed']},
        {'id': 'curated_books', 'enabled': True, 'kind': 'curated_books',
         'allowed_topics': ['pic_fundamentals'], 'books': [
             {'enabled': True, 'download_url': 'https://optics.byu.edu/docs/OpticsBook.pdf'},
             {'enabled': False, 'download_url': 'https://example.org/disabled.pdf'},
         ]},
    ]}
    all_urls = module.configured_urls(config, None)
    assert len(all_urls) == 3
    assert {row['source_id'] for row in all_urls} == {'ansys_optics', 'curated_books'}
    assert len(module.configured_urls(config, 'eda_automation')) == 2


def test_robots_http_error_is_distinct_from_article_403():
    probe = module.AccessProbe(['opg.optica.org'], 'test-agent', 2, 0)
    response = Mock()
    response.status = 406
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    probe._request = Mock(return_value=response)
    result = probe.probe('https://opg.optica.org/abstract.cfm?URI=test')
    assert result == ('robots_http_406', None, 'opg.optica.org')
    assert probe._request.call_count == 1  # article was not requested


def test_robots_redirect_to_access_challenge_is_reported_without_following():
    probe = module.AccessProbe(['opg.optica.org'], 'test-agent', 2, 0)
    response = Mock()
    response.status = 302
    response.headers.get.return_value = 'https://validate.perfdrive.com/?token=secret'
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    probe._request = Mock(return_value=response)
    assert probe.probe('https://opg.optica.org/abstract.cfm?URI=test') == (
        'robots_access_challenge', None, 'opg.optica.org'
    )
    assert probe._request.call_count == 1


def test_publisher_403_is_reported():
    probe = module.AccessProbe(['onlinelibrary.wiley.com'], 'test-agent', 2, 0)
    probe._robots_allowed = lambda url: True
    response = Mock()
    response.status = 403
    response.__enter__ = Mock(return_value=response)
    response.__exit__ = Mock(return_value=False)
    probe._request = Mock(return_value=response)
    assert probe.probe('https://onlinelibrary.wiley.com/doi/10.1/test') == (
        'http_403', 403, 'onlinelibrary.wiley.com'
    )
