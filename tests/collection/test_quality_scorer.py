import unittest
from datetime import date
from collection.config_loader import load_collection
from collection.quality_scorer import score_record
from collection.relevance_filter import valid_record


class QualityScorerTest(unittest.TestCase):
    def test_old_papers_remain_eligible_and_receive_recency_points(self):
        config = load_collection()
        topic = config["topics"]["pic_fundamentals"]
        record = {"title": "Photonic integrated circuit waveguide", "abstract": "Optical waveguide modes", "document_type": "journal_article"}
        baseline = score_record(record, topic, config["scoring"])
        for age, points in [(0, 10), (5, 10), (6, 10), (15, 10), (16, 5), (30, 5), (31, 5), (100, 5)]:
            with self.subTest(age=age):
                dated = {**record, "year": date.today().year - age}
                self.assertTrue(valid_record(dated, topic, config["constraints"]))
                self.assertEqual(score_record(dated, topic, config["scoring"]) - baseline, points)

    def test_strong_topic_match_scores_above_threshold(self):
        config = load_collection()
        record = {"title": "Silicon nitride SiN integrated photonics platform", "abstract": "Waveguide loss simulation results with geometry and width parameters", "body": "", "year": 2025, "document_type": "journal_article", "citation_count": 20}
        score = score_record(record, config["topics"]["sin_platform"], config["scoring"])
        self.assertGreaterEqual(score, config["scoring"]["selection"]["minimum_score"])
