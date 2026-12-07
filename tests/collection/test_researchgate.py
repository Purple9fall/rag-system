from bs4 import BeautifulSoup

from collection.auto_validation import validate_automatically
from collection.downloader import SourceAccessDenied
from collection.researchgate import page_matches_doi, vor_downloads, try_researchgate_fulltext
from test_fulltext_fallback import setup, pdf_bytes


PAGE = "https://www.researchgate.net/publication/123_Test"
DOI = '<meta name="citation_doi" content="10.1234/test">'


def soup(html):
    return BeautifulSoup(html, "html.parser")


def card(label="Version of record", link="/publication/123/download/file.pdf"):
    return f'<section data-document-id="a"><span>{label}</span><a href="{link}">Download full-text</a></section>'


def test_explicit_file_label_required():
    assert vor_downloads(soup(card()), PAGE)[0]["label"] == "Version of record"
    assert vor_downloads(soup(card("VoR")), PAGE)
    assert not vor_downloads(soup(card("Accepted manuscript")), PAGE)
    assert not vor_downloads(soup(card("Preprint")), PAGE)
    assert not vor_downloads(soup(card("Not VoR")), PAGE)
    assert not vor_downloads(soup('<p>A version of record exists.</p><a href="/x.pdf">Download</a>'), PAGE)
    assert not vor_downloads(soup('<div><span>VoR</span><a href="/x.pdf">Download</a></div>'), PAGE)


def test_one_file_label_cannot_authorize_another_file():
    html = ('<section data-document-id="a"><span>VoR</span><a href="/a.pdf">Download</a>'
            '<a href="/b.pdf">Download</a></section>')
    assert not vor_downloads(soup(html), PAGE)
    html = card() + '<section data-document-id="b"><a href="/b.pdf">Download</a></section>'
    assert len(vor_downloads(soup(html), PAGE)) == 1


def test_preview_not_accepted():
    assert not vor_downloads(soup(card() .replace("Download full-text", "Download preview")), PAGE)


def test_doi_in_references_does_not_identify_current_page():
    assert page_matches_doi(soup(DOI), "10.1234/test")
    assert not page_matches_doi(soup('<div>References: 10.1234/test</div>'), "10.1234/test")
    assert not page_matches_doi(soup('<meta name="citation_doi" content="10.9999/wrong">' + card()), "10.1234/test")


def enable(tmp_path):
    collector, source, record = setup(tmp_path)
    source["researchgate_fallback"]["enabled"] = True
    return collector, source, record


def test_vor_pdf_and_provenance(tmp_path):
    collector, source, record = enable(tmp_path)
    calls = []
    def fetch(url, policy):
        calls.append(url)
        assert policy["api_access_policy"] is None
        if "/search/" in url:
            return f'<a href="{PAGE}">Paper</a>'.encode(), "text/html", url
        if url.endswith(".pdf"):
            return pdf_bytes(), "application/pdf", url
        return (DOI + card()).encode(), "text/html", url
    collector._fetch = fetch
    assert try_researchgate_fulltext(collector, record, source)
    assert len(calls) == 3
    assert record["full_text_provider"] == "researchgate"
    assert record["full_text_version_label"] == "VoR"
    assert record["document_version"] == "published"
    assert record["full_text_version_evidence"]["basis"] == "file_scoped_vor_label"
    assert validate_automatically(record, source, 90, collector.constraints, True)[0] == "accepted"


def test_missing_vor_never_fetches_pdf(tmp_path):
    collector, source, record = enable(tmp_path)
    calls = []
    def fetch(url, policy):
        calls.append(url)
        if "/search/" in url:
            return f'<a href="{PAGE}">Paper</a>'.encode(), "text/html", url
        assert not url.endswith(".pdf")
        return (DOI + card("Accepted manuscript")).encode(), "text/html", url
    collector._fetch = fetch
    assert not try_researchgate_fulltext(collector, record, source)
    assert record["researchgate_status"] == "no_file_scoped_vor_label"
    assert len(calls) == 2


def test_source_blocked_after_403(tmp_path):
    collector, source, record = enable(tmp_path)
    calls = []
    def fetch(url, policy):
        calls.append(url)
        collector._blocked_hosts.add("www.researchgate.net")
        raise SourceAccessDenied("HTTP 403")
    collector._fetch = fetch
    assert not try_researchgate_fulltext(collector, record, source)
    assert record["researchgate_status"] == "access_denied"
    other = {**record, "doi": "10.1234/other"}
    assert not try_researchgate_fulltext(collector, other, source)
    assert other["researchgate_status"] == "not_attempted_source_blocked"
    assert len(calls) == 1


def test_validator_cannot_autoaccept_rg_without_vor(tmp_path):
    collector, source, record = enable(tmp_path)
    record.update(full_text_provider="researchgate", content_scope="full_text", document_version="unknown")
    decision, reasons = validate_automatically(record, source, 100, collector.constraints, True)
    assert decision == "rejected"
    assert "VoR" in reasons[0]


def test_pipeline_prefers_researchgate_to_unknown_secondary_pdf(tmp_path):
    collector, source, record = enable(tmp_path)
    calls = []
    def fetch(url, policy):
        calls.append(url)
        if url.startswith("https://doi.org/"):
            raise SourceAccessDenied("Publisher denied")
        if "/search/" in url:
            return f'<a href="{PAGE}">Paper</a>'.encode(), "text/html", url
        if url.endswith(".pdf"):
            return pdf_bytes(), "application/pdf", url
        return (DOI + card()).encode(), "text/html", url
    collector._fetch = fetch
    collector._prepare_publisher_record(record, source)
    assert record["full_text_provider"] == "researchgate"
    assert all("sci-hub" not in url for url in calls)


def test_vor_label_with_wrong_pdf_doi_is_rejected(tmp_path):
    collector, source, record = enable(tmp_path)
    def fetch(url, policy):
        if "/search/" in url:
            return f'<a href="{PAGE}">Paper</a>'.encode(), "text/html", url
        if url.endswith(".pdf"):
            return pdf_bytes("10.9999/wrong"), "application/pdf", url
        return (DOI + card()).encode(), "text/html", url
    collector._fetch = fetch
    assert not try_researchgate_fulltext(collector, record, source)
    assert record["researchgate_status"] == "no_public_vor_pdf"
    assert any("DOI not found" in error for error in record["retrieval_errors"])
    assert record.get("full_text_provider") != "researchgate"
