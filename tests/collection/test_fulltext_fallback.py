import copy
import hashlib
import io
import json

import pytest
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

from collection.auto_validation import validate_automatically
from collection.config_loader import load_collection
from collection.downloader import SourceAccessDenied
from collection.fulltext_fallback import inspect_pdf, try_fulltext_fallback
from collection.pipeline import Collector
from collection.publisher import collection_policy


def pdf_bytes(doi="10.1234/test"):
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})
    })
    stream = DecodedStreamObject()
    text = f"DOI: {doi} Silicon nitride SiN waveguide simulation geometry result"
    stream.set_data(f"BT /F1 12 Tf 30 750 Td ({text}) Tj ET".encode())
    page[NameObject("/Contents")] = writer._add_object(stream)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def setup(tmp_path):
    config = copy.deepcopy(load_collection())
    config.update(root=tmp_path, raw_dir=tmp_path / "raw",
                  manifest_file=tmp_path / "documents.jsonl",
                  collection_log_file=tmp_path / "log.jsonl")
    source = config["sources"][0]
    source["researchgate_fallback"]["enabled"] = False
    config["sources"] = [source]
    collector = Collector(config)
    record = dict(doi="10.1234/test", title="Silicon nitride SiN waveguide",
                  abstract="SiN waveguide simulation results with width and geometry parameters.",
                  year=2025, document_type="journal_article", journal_allowlisted=True,
                  container_title="Test journal", publisher="Test publisher",
                  url="https://doi.org/10.1234/test", collection_policy=collection_policy(source))
    return collector, source, record


def test_pdf_requires_matching_doi():
    assert inspect_pdf(pdf_bytes(), "10.1234/test")["pdf_page_count"] == 1
    with pytest.raises(ValueError, match="DOI not found"):
        inspect_pdf(pdf_bytes("10.9999/wrong"), "10.1234/test")
    with pytest.raises(ValueError, match="not a PDF"):
        inspect_pdf(b"<html>Login</html>", "10.1234/test")


def test_publisher_failure_uses_secondary_pdf(tmp_path):
    collector, source, record = setup(tmp_path)
    calls = []
    def fetch(url, policy):
        calls.append(url)
        if url.startswith("https://doi.org/"):
            raise SourceAccessDenied("publisher denied")
        assert policy["api_access_policy"] is None
        assert policy["allowed_fetch_domains"] == ["sci-hub.vn", "sci-net.xyz"]
        if url.endswith("file.pdf"):
            return pdf_bytes(), "application/pdf", url
        return b'<iframe src="/file.pdf"></iframe>', "text/html", url
    collector._fetch = fetch
    collector._prepare_publisher_record(record, source)
    assert record["content_scope"] == "full_text"
    assert record["full_text_provider"] == "scihub"
    assert record["full_text_doi_verified"] is True
    assert record["document_version"] == "unknown"
    assert record["reuse_rights_verified"] is False
    assert len(calls) == 3
    decision, reasons = validate_automatically(record, source, 90, collector.constraints, True)
    assert decision == "accepted"
    assert "secondary full-text version and reuse rights are not verified" in reasons


def test_trial_cache_reused_without_network(tmp_path):
    collector, source, record = setup(tmp_path)
    folder = tmp_path / source["full_text_fallback"]["trial_cache_dir"]
    folder.mkdir(parents=True)
    (folder / (hashlib.sha256(record["doi"].encode()).hexdigest() + ".pdf")).write_bytes(pdf_bytes())
    collector._fetch = lambda *args: pytest.fail("Cached fallback should not access network")
    assert try_fulltext_fallback(collector, record, source)
    assert record["full_text_cache_hit"] is True


def test_no_pdf_keeps_abstract_and_attempts_once_per_doi(tmp_path):
    collector, source, record = setup(tmp_path)
    calls = []
    def fetch(url, policy):
        calls.append(url)
        if url.startswith("https://doi.org/"):
            raise SourceAccessDenied("publisher denied")
        return b"<html>Not available</html>", "text/html", url
    collector._fetch = fetch
    first = dict(record)
    collector._prepare_publisher_record(first, source)
    second = dict(record)
    collector._prepare_publisher_record(second, source)
    assert first["content_scope"] == second["content_scope"] == "abstract_only"
    assert sum(url.startswith("https://sci-hub.vn/") for url in calls) == 1


def test_outside_pdf_host_is_not_fetched(tmp_path):
    collector, source, record = setup(tmp_path)
    calls = []
    def fetch(url, policy):
        calls.append(url)
        return b'<iframe src="https://unconfigured.example/file.pdf"></iframe>', "text/html", url
    collector._fetch = fetch
    assert not try_fulltext_fallback(collector, record, source)
    assert calls == ["https://sci-hub.vn/10.1234/test"]


def test_old_abstract_upgraded_and_rerun_reuses_pdf(tmp_path):
    collector, source, record = setup(tmp_path)
    old_file = tmp_path / "old.html"
    old_file.write_text("<html>Old abstract</html>")
    old = dict(record, identity="doi:10.1234/test", topic_id="sin_platform",
               file_path="old.html", content_scope="abstract_only", collection_policy="publisher_only_v1")
    collector.config["manifest_file"].write_text(json.dumps(old) + "\n")
    collector._discover_crossref = lambda *args: [dict(record)]
    calls = []
    def fetch(url, policy):
        calls.append(url)
        if url.startswith("https://doi.org/"):
            raise SourceAccessDenied("publisher denied")
        return pdf_bytes(), "application/pdf", url
    collector._fetch = fetch
    result = collector.run(["sin_platform"])
    assert result["full_text_saved"] == 1
    assert old_file.exists()
    entry = json.loads(collector.config["manifest_file"].read_text().splitlines()[-1])
    assert entry["file_path"].endswith(".pdf")
    assert entry["collection_policy"] == "publisher_then_scihub_v1"
    assert entry["full_text_provider"] == "scihub"
    assert entry["review_status"] == "accepted"
    before = len(calls)
    assert collector.run(["sin_platform"])["downloaded"] == 0
    assert len(calls) == before


def test_nature_photonics_issns_and_policy():
    source = load_collection()["sources"][0]
    journal = next(j for j in source["journals"] if j["name"] == "Nature Photonics")
    assert set(journal["issns"]) == {"1749-4885", "1749-4893"}
    assert collection_policy(source) == "publisher_researchgate_vor_then_scihub_v1"


def test_publisher_fulltext_precedes_secondary_source(tmp_path):
    collector, source, record = setup(tmp_path)
    record["publisher_landing_url"] = "https://www.nature.com/articles/test"
    record["licenses"] = [{"URL": "https://creativecommons.org/licenses/by/4.0/",
                          "content-version": "vor"}]
    calls = []
    def fetch(url, policy):
        calls.append(url)
        assert url == record["publisher_landing_url"]
        return pdf_bytes(), "application/pdf", url
    collector._fetch = fetch
    collector._prepare_publisher_record(record, source)
    assert record["content_scope"] == "full_text"
    assert record["document_version"] == "published"
    assert "full_text_provider" not in record
    assert len(calls) == 1


def test_wrong_secondary_pdf_preserves_abstract(tmp_path):
    collector, source, record = setup(tmp_path)
    def fetch(url, policy):
        if url.startswith("https://doi.org/"):
            raise SourceAccessDenied("Publisher denied")
        return pdf_bytes("10.9999/wrong"), "application/pdf", url
    collector._fetch = fetch
    collector._prepare_publisher_record(record, source)
    assert record["content_scope"] == "abstract_only"
    assert record["extension"] == ".html"
    assert any("DOI not found" in error for error in record["retrieval_errors"])
