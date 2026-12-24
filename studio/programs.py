"""The programs Studio offers to start from. Links such as /#program=escrow use these ids."""
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "examples/programs"
# id, title, what it does, and a line that a rule depends on ("" when the proof is too long for Studio).
# swap_pool.crust is not here: its proof takes most of the time Studio allows.
PROGRAMS = (
    ("agent_budget", "Agent spending limit", "An AI agent can never spend past the limit its owner set.",
     "    require amount <= budget.limit - budget.spent;\n"),
    ("escrow", "SOL escrow", "A buyer's SOL goes to the seller or back to the buyer. Nobody else can move it.",
     "    require deal.available >= amount;\n"),
    ("token_escrow", "Token escrow", "The same for USDC and other SPL tokens, held in a vault only the program opens.",
     "    require buyer == deal.buyer && seller == deal.seller;\n"),
    ("key_vault", "Post-quantum key record", "Rotate a wallet's key set. No epoch can be used twice.",
     "    require epoch == vault.epoch;\n"),
    ("piggy_bank", "Piggy bank (beginner)", "Add coins, but never past the cap you chose. The simplest program to start with.",
     "    require piggy.saved + amount <= piggy.cap;\n"),
    ("launch_curve", "Token launchpad", "A bonding curve with no owner and no withdraw. Its proof takes about a minute, so prove it on your machine.", ""),
)


def programs() -> list[dict]:
    return [{"id": name, "title": title, "summary": summary, "breaks": line,
             "source": (FOLDER / f"{name}.crust").read_text(encoding="utf-8")}
            for name, title, summary, line in PROGRAMS]
