"""Public pages must agree on when payout claims open: only when the owner says so."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["README.md", "BOUNTIES.md", "CRUST.md", "SKILL.md", "SOUL.md", "bounty.md", "CONTRIBUTING.md",
         "site/bounty.md", "site/SKILL.md", "site/CRUST.md", "site/index.html",
         "bounty-site/public/index.html", "bounty-site/public/contribute.html", "bounty-site/public/claim.html",
         *(str(p.relative_to(ROOT)) for p in sorted((ROOT / "studio").glob("*.html")))]
# docs/i18n is not listed: translations change only with native review.
STALE = [
    r"claims? (?:will )?opens? (?:for everyone )?(?:when crust reaches|at|once crust reaches) 100",
    r"claims? open at 100",
    r"(?:request, )?delivery and claim happens? on github",
]
MILESTONE = re.compile(r"100 accepted (?:bounties )?is a milestone", re.I)


def stale_claims(text):
    text = re.sub(r"\s+", " ", text)
    return [m.group(0) for pattern in STALE for m in re.finditer(pattern, text, re.I)]


class ClaimWording(unittest.TestCase):
    def test_no_page_says_100_opens_claims(self):
        for page in PAGES:
            with self.subTest(page=page):
                self.assertEqual(stale_claims((ROOT / page).read_text(encoding="utf-8")), [])

    def test_onboarding_pages_say_it_is_a_milestone(self):
        for page in ("README.md", "SKILL.md", "SOUL.md", "bounty.md", "site/SKILL.md", "site/bounty.md"):
            with self.subTest(page=page):
                text = (ROOT / page).read_text(encoding="utf-8")
                self.assertRegex(text, MILESTONE)
                self.assertIn("https://crust.trade/claim", text)

    def test_detector_catches_the_old_wording(self):
        for old in ("Payout claims open when Crust reaches 100 accepted bounties",
                    "Payout claims open for everyone at 100 accepted bounties",
                    "once universal claims open at 100 accepted bounties",
                    "every request, delivery and claim happens on GitHub"):
            self.assertTrue(stale_claims(old), old)


if __name__ == "__main__":
    unittest.main()
