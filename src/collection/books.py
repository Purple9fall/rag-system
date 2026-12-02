"""Download individually curated books; never infer permission from ISBN alone."""
import io
import logging

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from .downloader import SourceAccessDenied

log = logging.getLogger(__name__)


class BooksMixin:
    def _discover_books(self, source):
        cache = getattr(self, '_book_cache', {})
        self._book_cache = cache
        if source['id'] in cache:
            return [dict(r) for r in cache[source['id']]]
        records = []
        for book in source.get('books', []):
            if not book.get('enabled', False):
                continue
            if not book.get('download_url') or not book.get('rights_url'):
                raise ValueError('Enabled book requires download_url and rights_url')
            policy = {**source, 'allowed_fetch_domains': source['allowed_domains']}
            try:
                data, mime, url = self._fetch(book['download_url'], policy)
                if mime != 'application/pdf' or not data.startswith(b'%PDF-'):
                    raise ValueError('Book URL did not return a PDF')
                reader = PdfReader(io.BytesIO(data))
                if reader.is_encrypted:
                    raise ValueError('Encrypted book requires manual review')
                if len(reader.pages) > self.constraints['books']['max_pages']:
                    raise ValueError('Book exceeds configured page limit')
                sample_pages = min(len(reader.pages), self.constraints['books']['screening_pages'])
                text = '\n'.join(reader.pages[i].extract_text() or '' for i in range(sample_pages))
                if len(text.strip()) < self.constraints['quality']['min_body_characters']:
                    raise ValueError('Book has no usable text; OCR/manual review required')
                records.append({
                    'title': book['title'], 'authors': book['authors'],
                    'book_id': book['id'], 'isbn': book.get('isbn', []),
                    'edition': book.get('edition', 'unspecified'),
                    'year': book.get('year'), 'publisher': book['publisher'],
                    'url': book['download_url'], 'source_url': url,
                    'rights_url': book['rights_url'],
                    'rights_status': book.get('rights_status', 'needs_review'),
                    'document_type': 'book', 'content_scope': book['content_scope'],
                    'body': text, 'page_count': len(reader.pages),
                    'screening_pages': sample_pages,
                    'content': data, 'extension': '.pdf', 'metadata_only': False,
                    'book_allowlisted': True, 'collection_policy': 'curated_books_v1',
                })
            except (OSError, ValueError, PyPdfError, SourceAccessDenied) as exc:
                # Propagate to the pipeline so failure is counted and logged.
                log.warning('Book retrieval failed for %s: %s', book['id'], exc)
                raise
        cache[source['id']] = records
        return [dict(r) for r in records]
