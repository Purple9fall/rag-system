from types import SimpleNamespace
from unittest.mock import patch

import pytest
from collection.pipeline import Collector
from collection.auto_validation import validate_automatically


def book_source(c):
    return next(s for s in c.config['sources'] if s['id'] == 'curated_books')


def test_books_extract_and_record_rights_warning():
    c = Collector()
    s = book_source(c)
    c._fetch = lambda *args: (b'%PDF-1.7\nfixture', 'application/pdf', s['books'][0]['download_url'])
    reader = SimpleNamespace(is_encrypted=False, pages=[SimpleNamespace(extract_text=lambda: 'waveguide Maxwell equation propagation ' * 100)])
    with patch('collection.books.PdfReader', return_value=reader):
        records = c._discover_books(s)
    assert len(records) == 1  # Disabled commercial books never fetched.
    r = records[0]
    assert r['page_count'] == 1
    assert r['content_scope'] == 'full_book'
    decision, reasons = validate_automatically(r, s, 100, c.constraints, True)
    assert decision == 'accepted'
    assert 'book reuse rights require review' in reasons
    r['rights_status'] = 'approved'
    assert validate_automatically(r, s, 100, c.constraints, True)[0] == 'accepted'
    r['content_scope'] = 'sample_excerpt'
    assert validate_automatically(r, s, 100, c.constraints, True)[0] == 'accepted'


def test_books_reject_fake_pdf():
    c = Collector()
    c._fetch = lambda *args: (b'<html>Login</html>', 'text/html', 'https://optics.byu.edu/test')
    with pytest.raises(ValueError, match='PDF'):
        c._discover_books(book_source(c))


def test_book_pipeline_saves_file_with_rights_warning(tmp_path):
    c = Collector()
    s = book_source(c)
    c.config['sources'] = [s]
    c.config.update(root=tmp_path, raw_dir=tmp_path/'raw', manifest_file=tmp_path/'documents.jsonl', collection_log_file=tmp_path/'log.jsonl')
    c._fetch = lambda *args: (b'%PDF-1.7\n' + b'x'*600, 'application/pdf', s['books'][0]['download_url'])
    reader = SimpleNamespace(is_encrypted=False, pages=[SimpleNamespace(extract_text=lambda: 'waveguide Maxwell equation parameter measured ' * 100)])
    with patch('collection.books.PdfReader', return_value=reader):
        result = c.run(['pic_fundamentals'])
    assert result['downloaded'] == 1
    assert result['needs_review'] == 0
    assert result['auto_accepted'] == 1
