import os
from pathlib import Path

KATALOG = Path(__file__).resolve().parent.parent

class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY") or "tajny-klucz-sesji-tads-2026"
    SCIEZKA_DANYCH = str(KATALOG / "dane" / "zamowienia.csv")
    DEBUG = False
    WTF_I18N_ENABLED = False
    MAX_CONTENT_LENGTH = 1024 * 1024
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "sqlite:///panel.db")
    SQLALCHEMY_ECHO = False

class RozwojowaConfig(Config):
    DEBUG = True

KONFIGURACJE = {
    "rozwojowa": RozwojowaConfig,
    "produkcyjna": Config,
}
