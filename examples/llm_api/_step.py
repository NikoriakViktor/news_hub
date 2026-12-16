"""Спільне для прикладів кроку 7: шлях до коду кроку, щоб `import news_hub` брав саме steps/07_llm_api."""
import logging
import sys
from pathlib import Path

STEP = Path(__file__).resolve().parents[2] / "steps" / "07_llm_api"
if str(STEP) not in sys.path:
    sys.path.insert(0, str(STEP))


def show_log() -> None:
    """Журнал news_hub — у stdout, коротко: рівень, логер, повідомлення."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    logger = logging.getLogger("news_hub")
    logger.handlers[:] = [handler]
    logger.setLevel(logging.INFO)
