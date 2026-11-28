import unittest
import urllib.error
from protego import Protego
from unittest.mock import patch
from collection.downloader import Downloader, SourceAccessDenied


class DownloaderTest(unittest.TestCase):
    def test_pylumerical_robots_prefers_specific_allow(self):
        downloader = Downloader()
        origin = 'https://lumerical.docs.pyansys.com'
        downloader._robots[origin] = Protego.parse(
            'User-agent: *\nDisallow: /version/\nAllow: /version/stable/\nDisallow: /pull/'
        )
        self.assertTrue(downloader._allowed(origin + '/version/stable/examples.html'))
        self.assertFalse(downloader._allowed(origin + '/version/dev/examples.html'))

    def test_rejects_non_https(self):
        self.assertFalse(Downloader()._allowed("http://example.org/file.pdf"))

    def test_stops_requesting_host_after_forbidden(self):
        downloader = Downloader()
        downloader.constraints["download"]["respect_robots_txt"] = False
        source = {"id": "test", "min_interval_seconds": 0}
        error = urllib.error.HTTPError("https://example.org/x", 403, "Forbidden", {}, None)
        with patch("urllib.request.OpenerDirector.open", side_effect=error) as fetch:
            with self.assertRaises(SourceAccessDenied):
                downloader._fetch("https://example.org/x", source)
            with self.assertRaises(SourceAccessDenied):
                downloader._fetch("https://example.org/y", source)
            self.assertEqual(fetch.call_count, 1)

    def test_documented_api_exception_is_scoped_to_endpoint(self):
        downloader = Downloader()
        source = next(s for s in downloader.config["sources"] if s["id"] == "arxiv")
        self.assertTrue(downloader._allowed(source["endpoint"] + "?search_query=all:photonics", source))
        robots = Protego.parse("User-agent: *\nDisallow: /")
        downloader._robots["https://export.arxiv.org"] = robots
        self.assertFalse(downloader._allowed("https://export.arxiv.org/other", source))
        self.assertFalse(downloader._allowed("https://export.arxiv.org/api/query/other", source))

    def test_redirect_upgrades_publisher_http_and_blocks_other_hosts(self):
        downloader = Downloader()
        downloader.constraints['download']['respect_robots_txt'] = False
        source = {'id': 'test', 'min_interval_seconds': 0,
                  'allowed_fetch_domains': ['doi.org', 'ieeexplore.ieee.org']}
        error = urllib.error.HTTPError('https://doi.org/x', 403, 'Forbidden', {}, None)
        with patch('urllib.request.build_opener') as build:
            build.return_value.open.side_effect = error
            with self.assertRaises(SourceAccessDenied):
                downloader._fetch('https://doi.org/x', source)
            handler = build.call_args.args[0]
        request = urllib.request.Request('https://doi.org/x')
        target = handler.redirect_request(request, None, 302, '', {}, 'http://ieeexplore.ieee.org/document/1')
        self.assertEqual(target.full_url, 'https://ieeexplore.ieee.org/document/1')
        with self.assertRaises(ValueError):
            handler.redirect_request(request, None, 302, '', {}, 'https://arxiv.org/pdf/x')

    def test_access_challenge_blocks_publisher_and_hides_token(self):
        downloader = Downloader()
        downloader.constraints['download']['respect_robots_txt'] = False
        source = {'id': 'test', 'min_interval_seconds': 0,
                  'allowed_fetch_domains': ['doi.org', 'opg.optica.org']}
        error = urllib.error.HTTPError('https://doi.org/x', 403, 'Forbidden', {}, None)
        with patch('urllib.request.build_opener') as build:
            build.return_value.open.side_effect = error
            with self.assertRaises(SourceAccessDenied):
                downloader._fetch('https://doi.org/x', source)
            handler = build.call_args.args[0]
        request = urllib.request.Request('https://opg.optica.org/abstract.cfm')
        with self.assertRaisesRegex(SourceAccessDenied, 'access challenge') as caught:
            handler.redirect_request(request, None, 302, '', {},
                                     'https://validate.perfdrive.com/?secret=token')
        self.assertNotIn('secret', str(caught.exception))
        self.assertIn('opg.optica.org', downloader._blocked_hosts)
