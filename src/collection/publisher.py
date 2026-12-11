"""Publisher-first retrieval with an explicitly configured secondary PDF provider."""
import html
import json
import re
import logging
from urllib.parse import urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup

from .downloader import SourceAccessDenied
from .fulltext_fallback import try_fulltext_fallback
from .researchgate import try_researchgate_fulltext

log = logging.getLogger(__name__)

REVIEWED_ARTICLE_TYPES = frozenset({
    'article', 'research article', 'original article', 'review article', 'review',
})


def collection_policy(source: dict) -> str:
    if source.get('researchgate_fallback', {}).get('enabled'):
        return ('publisher_researchgate_vor_then_scihub_v1'
                if source.get('full_text_fallback', {}).get('enabled')
                else 'publisher_researchgate_vor_v1')
    if source.get('full_text_fallback', {}).get('enabled'):
        return 'publisher_then_scihub_v1'
    return 'publisher_only_v1'


def publisher_url(url: str, domains: list[str]) -> bool:
    parsed = urlparse(url)
    return parsed.scheme == 'https' and parsed.hostname in domains


def publisher_https(url: str, domains: list[str]) -> str:
    """Upgrade a Crossref publisher URL to HTTPS without changing its host."""
    parsed = urlparse(url)
    if parsed.scheme == 'http' and parsed.hostname in domains:
        return urlunparse(parsed._replace(scheme='https'))
    return url


class PublisherMixin:
    def _prepare_publisher_record(self, record: dict, source: dict) -> None:
        """Mutate a discovery record with full text, abstract HTML, or metadata only."""
        domains = source['publisher_domains']
        policy = {**source, 'allowed_fetch_domains': [*domains, 'doi.org'],
                  'api_access_policy': None}
        doi = record['doi'].lower().removeprefix('https://doi.org/')
        abstract = record.get('abstract', '')
        abstract_url = source['endpoint'] + '/' + doi
        record['license_urls'] = [
            item.get('URL', '') for item in record.get('licenses', [])
            if isinstance(item, dict) and item.get('URL')
        ]
        record.update(content_scope='metadata_only', metadata_only=True,
                      document_version='unknown', access_status='unknown')
        record['retrieval_errors'] = []
        pdf_links = []
        # A Crossref TDM link alone does not establish permission to fetch full text.
        oa = any('creativecommons.org/licenses/' in x.get('URL', '')
                 and x.get('content-version') == 'vor' for x in record.get('licenses', []))
        # Crossref may provide a publisher URL directly. Try it before the DOI
        # resolver, which can return 403 independently of the publisher.
        landing_urls = []
        primary = publisher_https(record.get('publisher_landing_url', ''), domains)
        if publisher_url(primary, domains):
            landing_urls.append(primary)
        for link in record.get('publisher_links', []):
            url = link.get('URL', '')
            if (publisher_url(url, domains) and link.get('content-type') == 'text/html'
                    and link.get('content-version') == 'vor'):
                landing_urls.append(url)
        if not any(urlparse(url).hostname in self._blocked_hosts for url in landing_urls):
            landing_urls.append('https://doi.org/' + doi)
        for landing_url in dict.fromkeys(landing_urls):
            if urlparse(landing_url).hostname in self._blocked_hosts:
                continue
            try:
                data, mime, final_url = self._fetch(landing_url, policy)
                if not publisher_url(final_url, domains):
                    raise ValueError('Landing page is not on an allowed publisher domain')
                complete, oa = self._read_publisher_page(record, data, mime, final_url, doi, oa, pdf_links)
                if complete:
                    record['access_status'] = 'full_text_retrieved'
                    return
                # A valid publisher page was reached. No need to resolve DOI again.
                break
            except (OSError, ValueError, SourceAccessDenied) as exc:
                reason = str(exc)
                if reason not in record['retrieval_errors']:
                    record['retrieval_errors'].append(reason)
                log.info('Publisher landing unavailable for %s: %s', doi, reason)
                if urlparse(landing_url).hostname in self._blocked_hosts and landing_url != 'https://doi.org/' + doi:
                    break
        if oa:
            pdf_links.extend(x.get('URL', '') for x in record.get('publisher_links', [])
                             if x.get('content-type') == 'application/pdf' and x.get('content-version') == 'vor')
            for url in dict.fromkeys(pdf_links):
                if not publisher_url(url, domains) or urlparse(url).hostname in self._blocked_hosts:
                    continue
                try:
                    data, mime, final_url = self._fetch(url, policy)
                    if publisher_url(final_url, domains) and mime == 'application/pdf' and data.startswith(b'%PDF-'):
                        record.update(content=data, extension='.pdf', metadata_only=False,
                                      content_scope='full_text', document_version='published', source_url=final_url,
                                      access_status='full_text_retrieved')
                        return
                except (OSError, ValueError, SourceAccessDenied) as exc:
                    record['retrieval_errors'].append(str(exc))
        if try_researchgate_fulltext(self, record, source):
            return
        if try_fulltext_fallback(self, record, source):
            return
        abstract = record.get('abstract', '')
        if abstract:
            self._set_html(record, abstract, 'abstract_only', record.get('abstract_source_url', abstract_url))
        if record.get('content_scope') != 'full_text':
            record['access_status'] = 'open_access_evidence_unavailable' if oa else 'unknown'

    def _read_publisher_page(self, record, data, mime, final_url, doi, oa, pdf_links):
        abstract = record.get('abstract', '')
        if mime == 'text/html':
            # Explicit decoding prevents BeautifulSoup's repeated charset guessing
            # warnings. The replacement marker remains visible if bytes are invalid.
            soup = BeautifulSoup(data.decode('utf-8', 'replace'), 'html.parser')
            def meta(name):
                node = soup.find('meta', attrs={'name': name})
                return node.get('content', '').strip() if node else ''
            page_doi = meta('citation_doi') or meta('dc.identifier') or meta('DC.Identifier')
            if page_doi and page_doi.lower().removeprefix('https://doi.org/').removeprefix('doi:') != doi:
                raise ValueError('Publisher page DOI mismatch')
            if page_doi:
                article_type = meta('citation_article_type')
                if not article_type and urlparse(final_url).hostname in {'nature.com', 'www.nature.com'}:
                    node = soup.select_one('.c-article-identifiers__item')
                    if node:
                        article_type = node.get_text(' ', strip=True)
                if article_type:
                    record['publisher_article_type'] = article_type.lower().replace('-', ' ')
            page_license_urls = [
                node.get('href', '') for node in soup.select('a[href*="creativecommons.org/licenses/"]')
                if node.get('href')
            ]
            record['license_urls'] = list(dict.fromkeys([*record.get('license_urls', []), *page_license_urls]))
            node = soup.select_one('#Abs1-content, #abstract, .abstract-text, .c-article-section__content[id*="Abs"]')
            page_abstract = meta('citation_abstract') or meta('dc.description') or (node.get_text(' ', strip=True) if node else '')
            if not page_abstract and urlparse(final_url).hostname == 'ieeexplore.ieee.org':
                for script in soup.find_all('script'):
                    match = re.search(r'xplGlobal\.document\.metadata\s*=\s*', script.get_text())
                    if match:
                        try:
                            metadata, _ = json.JSONDecoder().raw_decode(script.get_text()[match.end():])
                            if metadata.get('doi', '').lower() == doi:
                                page_abstract = BeautifulSoup(metadata.get('abstract', ''), 'html.parser').get_text(' ', strip=True)
                        except (ValueError, TypeError):
                            pass
            if not abstract and page_abstract:
                record['abstract'] = page_abstract
                record['abstract_source_url'] = final_url
            oa = oa or bool(page_license_urls)
            sections = soup.select('.c-article-section__content')
            sections = [n for n in sections if 'abs' not in n.get('id', '').lower()]
            body = '\n\n'.join(n.get_text(' ', strip=True) for n in sections)
            if oa and page_doi and len(sections) >= 2 and len(body) >= self.constraints['quality']['min_body_characters']:
                self._set_html(record, body, 'full_text', final_url)
                record['access_status'] = 'full_text_retrieved'
                return True, oa
            pdf = meta('citation_pdf_url')
            if pdf and page_doi:
                pdf_links.append(urljoin(final_url, pdf))
        elif mime == 'application/pdf' and oa and data.startswith(b'%PDF-'):
            record.update(content=data, extension='.pdf', metadata_only=False,
                          content_scope='full_text', document_version='published', source_url=final_url,
                          access_status='full_text_retrieved')
            return True, oa
        return False, oa

    @staticmethod
    def _set_html(record, text, scope, url):
        label = 'Abstract only — not full text' if scope == 'abstract_only' else 'Publisher full text'
        content = (f'<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(record["title"])}</title></head>'
                   f'<body><h1>{html.escape(record["title"])}</h1><p>{label}</p>'
                   f'<p>DOI: {html.escape(record["doi"])}</p><p>{html.escape(text)}</p></body></html>')
        if scope == 'full_text':
            record['body'] = text
        record.update(content=content.encode(), extension='.html', metadata_only=False,
                      content_scope=scope, document_version='published' if scope == 'full_text' else 'abstract',
                      source_url=url)
