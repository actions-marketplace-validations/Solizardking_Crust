"""The catalog covers every ledger slot without inventing awards or proof verdicts."""
import json
import unittest
from pathlib import Path
from studio import toolchain

ROOT = Path(__file__).resolve().parents[1]


class ResearchCatalogTest(unittest.TestCase):
    def test_snapshot_covers_all_slots_without_mutating_status(self):
        ledger = json.loads((ROOT / 'bounties/ledger.json').read_bytes())
        catalog = json.loads((ROOT / 'site/research-catalog.json').read_bytes())
        fields = ('slot_id', 'status', 'stage', 'reward_sol', 'contributor')
        expected = sorted(tuple(s[k] for k in fields) for s in ledger['slots'])
        actual = sorted(tuple(s[k] for k in fields) for s in catalog['slots'])
        self.assertEqual(actual, expected)
        self.assertTrue(all(s['references'] for s in catalog['slots'] if s['status'] == 'accepted'))
        self.assertTrue(all('tx_signature' not in s and 'paid_amount' not in s for s in catalog['slots']))

    def test_native_pq_and_pending_reviews(self):
        catalog = json.loads((ROOT / 'site/research-catalog.json').read_bytes())
        rows = {r['url']: r for r in catalog['research']}
        self.assertIn('https://github.com/Solizardking/Crust/pull/399', rows)
        self.assertIn('https://github.com/Solizardking/pqai/pull/41', rows)
        self.assertTrue(all(r['record_status'] in ('submitted', 'merged_reference') for r in rows.values()))
        self.assertEqual(toolchain.call_tool('crust_research_list', {})['ecosystem_catalog_url'], 'https://crust.trade/research-catalog.json')

if __name__ == '__main__':
    unittest.main()
