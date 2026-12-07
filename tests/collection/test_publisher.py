import copy
import json
import tempfile
from pathlib import Path

from collection.config_loader import load_collection
from collection.downloader import SourceAccessDenied
from collection.pipeline import Collector
from collection.auto_validation import validate_automatically


def setup():
    c = Collector(copy.deepcopy(load_collection()))
    source = c.config['sources'][0]
    # Publisher-only regression tests keep the secondary provider disabled.
    source['full_text_fallback']['enabled'] = False
    source['researchgate_fallback']['enabled'] = False
    record = dict(title='Silicon nitride SiN integrated photonics waveguide',
                  abstract='Waveguide geometry parameters and simulation results.',
                  doi='10.1234/test', url='https://doi.org/10.1234/test',
                  year=2025, document_type='journal_article', journal_allowlisted=True,
                  container_title='Test journal', collection_policy='publisher_only_v1')
    return c, source, record


def test_forbidden_falls_back_to_labeled_escaped_abstract():
    c, source, r = setup()
    r['abstract'] += ' <unsafe>'
    def fail(*args):
        raise SourceAccessDenied('403')
    c._fetch = fail
    c._prepare_publisher_record(r, source)
    assert r['content_scope'] == 'abstract_only'
    assert b'&lt;unsafe&gt;' in r['content']
    assert b'not full text' in r['content']
    assert validate_automatically(r, source, 100, c.constraints, True)[0] == 'accepted'


def test_no_abstract_is_metadata_only():
    c, source, r = setup()
    r['abstract'] = ''
    c._fetch = lambda *args: (b'<html>Sign in</html>', 'text/html', 'https://www.nature.com/articles/test')
    c._prepare_publisher_record(r, source)
    assert r['content_scope'] == 'metadata_only'
    assert 'content' not in r


def test_publisher_article_type_is_recorded_as_validation_warning():
    c, source, record = setup()
    record.update(document_version='published', content_scope='full_text')
    assert 'published research or review article type was not verified' in validate_automatically(record, source, 100, c.constraints, True)[1]
    for label, warning_expected in [('Research Article', False), ('Editorial', True)]:
        page = (f'<meta name="citation_doi" content="{record["doi"]}">'
                f'<meta name="citation_article_type" content="{label}">').encode()
        c._read_publisher_page(record, page, 'text/html', 'https://www.nature.com/articles/test',
                               record['doi'], False, [])
        decision, reasons = validate_automatically(record, source, 100, c.constraints, True)
        assert decision == 'accepted'
        assert ('published research or review article type was not verified' in reasons) == warning_expected


def test_publisher_abstract_when_crossref_missing():
    c, source, r = setup()
    r['abstract'] = ''
    c._fetch = lambda *args: (b'<meta name="citation_doi" content="10.1234/test"><meta name="citation_abstract" content="Optical waveguide theory">', 'text/html', 'https://www.nature.com/articles/test')
    c._prepare_publisher_record(r, source)
    assert r['abstract'] == 'Optical waveguide theory'
    assert r['content_scope'] == 'abstract_only'


def test_paywall_page_not_full_text():
    c, source, r = setup()
    c._fetch = lambda *args: (b'<article>' + b'Subscribe now ' * 1000 + b'</article>', 'text/html', 'https://www.nature.com/articles/test')
    c._prepare_publisher_record(r, source)
    assert r['content_scope'] == 'abstract_only'


def test_open_publisher_sections_are_fulltext():
    c, source, r = setup()
    page = ('<meta name="citation_doi" content="10.1234/test">'
            '<a href="https://creativecommons.org/licenses/by/4.0/">License</a>'
            '<div class="c-article-section__content">' + 'Methods ' * 100 + '</div>'
            '<div class="c-article-section__content">' + 'Results ' * 100 + '</div>')
    c._fetch = lambda *args: (page.encode(), 'text/html', 'https://www.nature.com/articles/test')
    c._prepare_publisher_record(r, source)
    assert r['content_scope'] == 'full_text'


def test_outside_domain_never_allowed_even_without_robots():
    c, source, r = setup()
    c.constraints['download']['respect_robots_txt'] = False
    policy = {**source, 'allowed_fetch_domains': source['publisher_domains']}
    assert not c._allowed('https://arxiv.org/pdf/test', policy)
    assert not c._allowed('https://www.nature.com.evil.example/file', policy)


def test_crossref_excludes_wrong_journal_and_conference():
    c, source, r = setup()
    items = [dict(type='journal-article', DOI='10.1/x', ISSN=['9999-9999']),
             dict(type='proceedings-article', DOI='10.1/y', ISSN=['0733-8724'])]
    c._fetch = lambda url, src: (json.dumps({'message': {'items': items}}).encode(), 'application/json', url)
    assert c._discover_crossref(source, 'waveguide', 4) == []


def test_legacy_metadata_upgrades_then_rerun_deduplicates():
    c, source, r = setup()
    c.config['sources'] = [source]
    c.config['scoring']['selection']['minimum_score'] = 0
    c._discover_crossref = lambda *args: [dict(r)]
    calls = []
    def fetch(*args):
        calls.append(args[0])
        raise SourceAccessDenied('403')
    c._fetch = fetch
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        c.config.update(root=root, raw_dir=root/'raw', manifest_file=root/'documents.jsonl', collection_log_file=root/'log.jsonl')
        c.config['manifest_file'].write_text(json.dumps({'identity': 'doi:10.1234/test', 'topic_id': 'sin_platform', 'file_path': None}) + '\n')
        first = c.run(['sin_platform'])
        assert first['downloaded'] == 1
        entry = json.loads(c.config['manifest_file'].read_text().splitlines()[-1])
        assert entry['content_scope'] == 'abstract_only'
        assert (root/entry['file_path']).is_file()
        assert entry['review_status'] == 'accepted'
        assert c.run(['sin_platform'])['downloaded'] == 0
        assert len(calls) == 1
        assert c.run(['sin_platform'], refresh_abstracts=True)['abstract_saved'] == 1
        assert len(calls) == 2


def test_default_sources_disable_preprints():
    c, source, r = setup()
    assert not next(s for s in c.config['sources'] if s['id'] == 'arxiv')['enabled']
    assert 'preprint' not in c.constraints['eligibility']['document_types']


def test_direct_publisher_link_works_without_doi_resolver():
    c, source, r = setup()
    r['abstract'] = ''
    direct = 'https://www.nature.com/articles/test'
    r['publisher_links'] = [{'URL': direct, 'content-type': 'text/html', 'content-version': 'vor'}]
    calls = []
    def fetch(url, policy):
        calls.append(url)
        if url.startswith('https://doi.org/'):
            raise SourceAccessDenied('doi.org returned HTTP 403')
        return (b'<meta name="citation_doi" content="10.1234/test">'
                b'<meta name="citation_abstract" content="Optical waveguide modes">',
                'text/html', direct)
    c._fetch = fetch
    c._prepare_publisher_record(r, source)
    assert calls == [direct]
    assert r['content_scope'] == 'abstract_only'
    assert r['abstract'] == 'Optical waveguide modes'


def test_crossref_http_primary_is_upgraded_to_https():
    c, source, r = setup()
    r['publisher_landing_url'] = 'http://ieeexplore.ieee.org/document/1234/'
    calls = []
    def fetch(url, policy):
        calls.append(url)
        return b'<meta name="citation_doi" content="10.1234/test">', 'text/html', url
    c._fetch = fetch
    c._prepare_publisher_record(r, source)
    assert calls == ['https://ieeexplore.ieee.org/document/1234/']


def test_blocked_publisher_stops_repeated_doi_requests():
    c, source, r = setup()
    direct = 'https://opg.optica.org/abstract.cfm?URI=ol-1-2'
    r['publisher_landing_url'] = direct
    calls = []
    def fetch(url, policy):
        calls.append(url)
        if url == direct:
            c._blocked_hosts.add('opg.optica.org')
            raise SourceAccessDenied('Host opg.optica.org redirected to an access challenge')
        raise AssertionError('Blocked publisher should not be retried via doi.org')
    c._fetch = fetch
    c._prepare_publisher_record(r, source)
    assert calls == [direct]
    assert r['content_scope'] == 'abstract_only'


def test_ingestion_uses_latest_decision_and_labels_abstract(tmp_path):
    from types import SimpleNamespace
    from unittest.mock import Mock, patch
    from ingestion.collection import ingest_collection
    c, _, _ = setup()
    manifest = tmp_path / 'documents.jsonl'
    records = [
        dict(identity='doi:a', topic_id='sin_platform', review_status='accepted', file_path='a.pdf'),
        dict(identity='doi:a', topic_id='sin_platform', review_status='needs_review', file_path='a.pdf'),
        dict(identity='doi:b', topic_id='sin_platform', review_status='accepted', file_path='b.html', content_scope='abstract_only'),
    ]
    manifest.write_text('\n'.join(json.dumps(r) for r in records))
    (tmp_path / 'b.html').write_text('<html><body>Abstract only</body></html>')
    c.config.update(root=tmp_path, manifest_file=manifest)
    ingestor = Mock()
    ingestor.ingest_file.return_value = 'ingested'
    with patch.dict('sys.modules', {
        'rag.config': SimpleNamespace(load_settings=lambda: None),
        'rag.factory': SimpleNamespace(build_ingestor=lambda _: ingestor),
    }):
        result = ingest_collection(c.config, ['sin_platform'])
    assert result['not_accepted'] == 1
    ingestor.ingest_file.assert_called_once()
    assert 'content_scope:abstract_only' in ingestor.ingest_file.call_args.kwargs['tags']


def test_coverage_excludes_abstract_and_duplicate_manifest_rows(tmp_path):
    from collection.coverage_checker import topic_coverage
    manifest = tmp_path / 'documents.jsonl'
    full = dict(identity='doi:a', topic_id='sin_platform', file_path='a.pdf', content_scope='full_text')
    abstract = dict(identity='doi:b', topic_id='sin_platform', file_path='b.html', content_scope='abstract_only')
    manifest.write_text('\n'.join(json.dumps(r) for r in [full, full, abstract]))
    assert topic_coverage(manifest, ['sin_platform']) == {'sin_platform': 1}
