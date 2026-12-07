import json
import unittest
import urllib.parse
from datetime import date
from unittest.mock import patch
from collection.pipeline import Collector


class SearchTest(unittest.TestCase):
    def test_crossref_year_split_preserves_budget_and_journal_filter(self):
        collector = Collector()
        requested = []

        def fetch(url, source):
            requested.append(urllib.parse.parse_qs(urllib.parse.urlparse(url).query))
            item = {"type": "journal-article", "DOI": "10.1/shared", "ISSN": ["1234-5678"], "title": ["PIC design"]}
            return json.dumps({"message": {"items": [item]}}).encode(), "application/json", url

        collector._fetch = fetch
        source = {"endpoint": "https://example.org/works", "search_parameter": "query.bibliographic", "max_results_per_request": 100,
                  "journals": [{"name": "Test", "issns": ["1234-5678"]}],
                  "discovery_year_split": {"enabled": True, "recent_years": 4, "older_share": 0.7}}
        with patch("collection.search.date") as clock:
            clock.today.return_value = date(2026, 12, 6)
            records = collector._discover_crossref(source, "PIC waveguide", 10)
        self.assertEqual([int(p["rows"][0]) for p in requested], [7, 3])
        self.assertEqual(requested[0]["filter"], ["type:journal-article,issn:1234-5678,until-pub-date:2022-12-31"])
        self.assertEqual(requested[1]["filter"], ["type:journal-article,issn:1234-5678,from-pub-date:2023-01-01"])
        self.assertTrue(all(p["query.bibliographic"] == ["PIC waveguide"] for p in requested))
        self.assertEqual(len(records), 1)

    def test_crossref_unsplit_for_disabled_or_single_row_budget(self):
        for split, limit in [({}, 10), ({"enabled": False}, 10), ({"enabled": True}, 1)]:
            with self.subTest(split=split, limit=limit):
                collector = Collector()
                requested = []
                collector._fetch = lambda url, source: (requested.append(url) or b'{"message":{"items":[]}}', "application/json", url)
                source = {"endpoint": "https://example.org/works", "search_parameter": "query.bibliographic", "max_results_per_request": 100,
                          "journals": [{"name": "Test", "issns": ["1234-5678"]}], "discovery_year_split": split}
                collector._discover_crossref(source, "PIC", limit)
                self.assertEqual(len(requested), 1)
                params = urllib.parse.parse_qs(urllib.parse.urlparse(requested[0]).query)
                self.assertEqual(params["rows"], [str(limit)])
                self.assertEqual(params["filter"], ["type:journal-article,issn:1234-5678"])

    def test_crossref_response_mapping(self):
        collector = Collector()
        collector._fetch = lambda url, source: (json.dumps({"message": {"items": [{"type": "journal-article", "title": ["PIC design"], "abstract": "<p>Optical <b>waveguides</b></p>", "DOI": "10.1/x", "ISSN": ["1234-5678"], "resource": {"primary": {"URL": "https://opg.optica.org/abstract.cfm?URI=test"}}, "published": {"date-parts": [[2024]]}}]}}).encode(), "application/json", url)
        records = collector._discover_crossref({"endpoint": "https://example.org/works", "search_parameter": "query.bibliographic", "max_results_per_request": 10, "journals": [{"name": "Test", "issns": ["1234-5678"]}]}, "PIC", 10)
        self.assertEqual(records[0]["doi"], "10.1/x")
        self.assertEqual(records[0]["abstract"], "Optical waveguides")
        self.assertEqual(records[0]["publisher_landing_url"], "https://opg.optica.org/abstract.cfm?URI=test")

    def test_arxiv_pdf_link_uses_https(self):
        collector = Collector()
        feed = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/1234.5678</id><title>Photonic waveguide</title><summary>Guided modes</summary><published>2024-01-01</published><link title="pdf" href="http://arxiv.org/pdf/1234.5678"/></entry></feed>'
        collector._fetch = lambda url, source: (feed, "application/atom+xml", url)
        source = {"endpoint": "https://export.arxiv.org/api/query", "search_parameter": "search_query", "max_results_per_request": 10}
        records = collector._discover_arxiv(source, "photonic waveguide", 10)
        self.assertEqual(records[0]["download_url"], "https://arxiv.org/pdf/1234.5678")

    def test_arxiv_query_keeps_configured_expression(self):
        collector = Collector()
        requested = []
        collector._fetch = lambda url, source: (requested.append(url) or b'<feed xmlns="http://www.w3.org/2005/Atom"/>', "application/atom+xml", url)
        source = {"endpoint": "https://export.arxiv.org/api/query", "search_parameter": "search_query", "max_results_per_request": 10}
        collector._discover_arxiv(source, "all:photonic AND all:waveguide", 10)
        self.assertEqual(urllib.parse.parse_qs(urllib.parse.urlparse(requested[0]).query)["search_query"], ["all:photonic AND all:waveguide"])
