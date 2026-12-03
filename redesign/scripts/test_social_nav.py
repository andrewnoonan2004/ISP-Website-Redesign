"""Unit tests for social navigation target registry and simulated demo dataset."""
import json
from pathlib import Path
import unittest

import build_social_targets

ROOT = Path(__file__).resolve().parents[1]


class SocialNavDataTests(unittest.TestCase):
    def test_social_targets_cover_pages_courses_people_topics_guides_and_funding(self):
        payload = build_social_targets.build_social_targets()
        targets = payload['targets']
        self.assertGreaterEqual(len(targets), 260)

        for slug in build_social_targets.CORE_PAGES:
            self.assertIn(f'page:{slug}', targets)
        self.assertIn('course:issp-2071', targets)
        self.assertIn('course:issp-2170', targets)
        self.assertIn('person:peter-brusilovsky', targets)
        self.assertIn('person:diane-litman', targets)
        self.assertIn('guide:registration', targets)
        self.assertIn('guide:permissions', targets)
        self.assertIn('guide:travel-grants', targets)
        self.assertIn('funding:phd-funding', targets)
        self.assertIn('funding:ms-funding', targets)

        for tid, info in targets.items():
            url = info['url']
            self.assertFalse(url.startswith('/'), f'{tid} URL must be relative: {url}')
            self.assertFalse(url.startswith('http://') or url.startswith('https://'), f'{tid} URL must be local: {url}')
            target_file = ROOT / url.split('#', 1)[0].split('?', 1)[0]
            self.assertTrue(target_file.exists(), f'Missing file for {tid}: {target_file}')

        for topic_name, meta in payload['topic_crosslinks'].items():
            rg_path = ROOT / meta['research_group_url']
            self.assertTrue(rg_path.exists(), f'Missing research group page for {topic_name}: {rg_path}')

    def test_demo_dataset_references_only_valid_targets_and_is_explicitly_labeled(self):
        targets_payload = build_social_targets.build_social_targets()
        targets = targets_payload['targets']
        demo = build_social_targets.build_social_demo()

        self.assertTrue(demo['is_demo'])
        self.assertIn('Simulated', demo['notice'])

        for cohort_name, bucket in demo['cohorts'].items():
            for tid in bucket.get('items', {}):
                self.assertIn(tid, targets, f'Invalid demo item {tid} in cohort {cohort_name}')
            for page_slug, trails in bucket.get('co_navigation', {}).items():
                self.assertIn(f'page:{page_slug}', targets)
                for trail in trails:
                    self.assertIn(trail['target_id'], targets, f'Invalid co-nav target {trail["target_id"]}')
                    self.assertFalse(trail['url'].startswith('/'))

        for tid, alert in demo['flag_alerts'].items():
            self.assertIn(tid, targets)
            self.assertTrue(alert['is_demo'])

        for tip in demo['peer_tips']:
            self.assertIn(tip['target_id'], targets)
            self.assertTrue(tip['is_demo'])

        serialized = json.dumps(demo)
        self.assertNotIn('hail to possible', serialized.lower())


if __name__ == '__main__':
    unittest.main()
