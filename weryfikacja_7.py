"""Weryfikacja rezultatów ćwiczeń 7 (Autoryzacja i uwierzytelnianie).

Plik należy umieścić w katalogu projektu srodowisko-tads (obok katalogu app/)
i uruchamiać przy aktywnym środowisku wirtualnym:

    python verify_ex7.py

Skrypt pracuje na własnej, tymczasowej bazie SQLite: sam stosuje migracje z katalogu
migrations/, tworzy konta testowe (czytelnik, dwóch analityków, kierownik, konto nieaktywne)
i usuwa plik po zakończeniu. Plik instance/panel.db oraz pliki projektu nie są zmieniane.
Można go uruchamiać po każdym zadaniu — liczba sprawdzeń zgodnych powinna rosnąć.
Nazwy w raporcie zapisano bez znaków diakrytycznych, aby były czytelne w każdej konsoli.
"""

import contextlib
import importlib
import logging
import os
import re
import shutil
import statistics
import sys
import tempfile
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

KORZEN = Path(__file__).resolve().parent
sys.path.insert(0, str(KORZEN))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(errors="replace")

try:  # odpowiednik wczytywania pliku .env przez polecenie flask
    from dotenv import load_dotenv

    load_dotenv(KORZEN / ".env")
except ImportError:
    pass

KATALOG_TYMCZASOWY = tempfile.mkdtemp(prefix="verify_ex7_")
PLIK_BAZY = os.path.join(KATALOG_TYMCZASOWY, "test.db").replace("\\", "/")
os.environ["DATABASE_URL"] = "sqlite:///" + PLIK_BAZY

HASLA = {"anna": "haslo-anny-123", "jan": "haslo-jana-5555", "ewa": "haslo-ewy-7890", "marek": "haslo-marka-456",
         "nieaktywny": "haslo-nieaktywne-1"}
ROLE = {"anna": "analityk", "jan": "analityk", "ewa": "czytelnik", "marek": "kierownik", "nieaktywny": "analityk"}
KOMUNIKAT_BLEDU = "Nieprawidłowy login albo hasło"


class Brak(Exception):
    """Brak elementu wymaganego przez sprawdzenie; komunikat trafia do raportu."""


STAN = {"aplikacja": None, "uklad": None, "migracje": None, "konta": None, "klienci": {}}
SPRAWDZENIA = []


def sprawdzenie(zadanie, opis):
    def dekorator(funkcja):
        SPRAWDZENIA.append((zadanie, opis, funkcja))
        return funkcja

    return dekorator


# ---------------------------------------------------------------- narzędzia

@contextlib.contextmanager
def cisza():
    logging.disable(logging.CRITICAL)
    try:
        yield
    finally:
        logging.disable(logging.NOTSET)


def zaladuj_aplikacje():
    try:
        modul = importlib.import_module("app")
    except Exception as blad:  # noqa: BLE001 — raport ma wskazać każdą przyczynę
        return None, f"import app: {type(blad).__name__}: {blad}"
    if not hasattr(modul, "create_app"):
        return None, "pakiet app nie zawiera funkcji create_app"
    try:
        return modul.create_app(), "pakiet app z funkcja create_app"
    except Exception as blad:  # noqa: BLE001
        return None, f"create_app(): {type(blad).__name__}: {blad}"


def wymagana_aplikacja():
    if STAN["aplikacja"] is None:
        raise Brak(f"aplikacja niedostepna: {STAN['uklad']}")


def zastosuj_migracje():
    if STAN["aplikacja"] is None:
        STAN["migracje"] = "aplikacja niedostepna"
        return
    katalog = KORZEN / "migrations"
    if not (katalog / "versions").is_dir() or not list((katalog / "versions").glob("*.py")):
        STAN["migracje"] = "brak migracji w katalogu migrations/versions"
        return
    try:
        from flask_migrate import upgrade

        with cisza(), STAN["aplikacja"].app_context():
            upgrade(directory=str(katalog))
        STAN["migracje"] = "ok"
    except Exception as blad:  # noqa: BLE001
        STAN["migracje"] = f"{type(blad).__name__}: {str(blad).splitlines()[0] if str(blad) else ''}"[:90]


def baza_gotowa():
    wymagana_aplikacja()
    if STAN["migracje"] != "ok":
        raise Brak("migracje nie zostaly zastosowane: " + str(STAN["migracje"]))


def w_kontekscie(funkcja, *args, **kwargs):
    baza_gotowa()
    with STAN["aplikacja"].app_context():
        return funkcja(*args, **kwargs)


def modele():
    if not (KORZEN / "app" / "models.py").is_file():
        raise Brak("brak pliku app/models.py")
    return importlib.import_module("app.models")


def uzytkownik_klasa():
    klasa = getattr(modele(), "Uzytkownik", None)
    if klasa is None:
        raise Brak("brak klasy Uzytkownik w app/models.py")
    return klasa


def baza():
    wymagana_aplikacja()
    if not (KORZEN / "app" / "extensions.py").is_file():
        raise Brak("brak pliku app/extensions.py")
    return importlib.import_module("app.extensions").db


def sql(zapytanie):
    from sqlalchemy import text

    return baza().session.execute(text(zapytanie))


def uslugi():
    wymagana_aplikacja()
    return importlib.import_module("app.services")


def konta():
    """Tworzy konta testowe przez model studenta (ustaw_haslo); wykonywane jednokrotnie."""
    if STAN["konta"] is None:
        baza_gotowa()
        U = uzytkownik_klasa()
        db = baza()

        def utworz():
            for login, haslo in HASLA.items():
                u = U(login=login, rola=ROLE[login])
                u.ustaw_haslo(haslo)
                if login == "nieaktywny":
                    u.aktywne = False
                db.session.add(u)
            db.session.commit()
            return {u.login: u.id for u in db.session.scalars(db.select(U))}

        STAN["konta"] = w_kontekscie(utworz)
    return STAN["konta"]


def dane_poczatkowe():
    baza_gotowa()
    if w_kontekscie(lambda: sql("SELECT COUNT(*) FROM zamowienie").scalar()) == 0:
        with STAN["aplikacja"].app_context():
            with open(STAN["aplikacja"].config["SCIEZKA_DANYCH"], "rb") as plik:
                uslugi().wczytaj_zbior(plik)


def tresc(odp):
    return odp.get_data(as_text=True)


def token(klient, adres):
    m = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', tresc(klient.get(adres)))
    return m.group(1) if m else ""


def zaloguj(klient, login, haslo, zapamietaj=False, nastepny=None):
    adres = "/logowanie" + (f"?next={nastepny}" if nastepny is not None else "")
    dane = {"login": login, "haslo": haslo, "csrf_token": token(klient, adres)}
    if zapamietaj:
        dane["zapamietaj"] = "y"
    return klient.post(adres, data=dane)


def klient_goscia():
    wymagana_aplikacja()
    return STAN["aplikacja"].test_client()


def klient_dla(login):
    """Zalogowany klient testowy (jedna sesja na konto, zapamiętywana)."""
    konta()
    dane_poczatkowe()
    if login not in STAN["klienci"]:
        k = klient_goscia()
        odp = zaloguj(k, login, HASLA[login])
        if odp.status_code != 303:
            raise Brak(f"logowanie konta {login} nie powiodlo sie (kod {odp.status_code})")
        STAN["klienci"][login] = k
    return STAN["klienci"][login]


def lokalizacja(odp):
    return (odp.headers.get("Location") or "").replace("http://localhost", "")


# ------------------------------------------------------------------ zadanie 1

@sprawdzenie(1, "Flask-Login zainstalowany, wpis w requirements.txt, obiekt login_manager")
def _():
    from importlib import metadata

    try:
        wersja = metadata.version("flask-login")
    except metadata.PackageNotFoundError:
        return False, "brak pakietu Flask-Login w srodowisku"
    if "flask-login" not in (KORZEN / "requirements.txt").read_text(encoding="utf-8").lower():
        return False, "brak wpisu w requirements.txt"
    wymagana_aplikacja()
    from flask_login import LoginManager

    ext = importlib.import_module("app.extensions")
    return isinstance(getattr(ext, "login_manager", None), LoginManager), wersja


@sprawdzenie(1, "Model Uzytkownik (UserMixin): login, skrot_hasla, rola, aktywne")
def _():
    from flask_login import UserMixin

    U = uzytkownik_klasa()
    kolumny = {c.name for c in U.__table__.columns}
    zgodne = U.__table__.name == "uzytkownik" and {"id", "login", "skrot_hasla", "rola", "aktywne"} <= kolumny and issubclass(U, UserMixin)
    return zgodne, sorted(kolumny)


@sprawdzenie(1, "Login niepowtarzalny (UNIQUE na kolumnie login)")
def _():
    from sqlalchemy import UniqueConstraint

    U = uzytkownik_klasa()
    kolumna = U.__table__.columns.get("login")
    jawne = [{c.name for c in k.columns} for k in U.__table__.constraints if isinstance(k, UniqueConstraint)]
    zgodne = bool(kolumna is not None and (kolumna.unique or {"login"} in jawne))
    return zgodne, "UNIQUE" if zgodne else "brak ograniczenia"


@sprawdzenie(1, "Migracje stosuja sie na pustej bazie: tabela uzytkownik")
def _():
    wymagana_aplikacja()
    if STAN["migracje"] != "ok":
        return False, STAN["migracje"]
    tabele = w_kontekscie(lambda: set(sql("SELECT name FROM sqlite_master WHERE type='table'").scalars()))
    return "uzytkownik" in tabele, sorted(tabele)


@sprawdzenie(1, "Haslo jako skrot z sola: ustaw_haslo i sprawdz_haslo")
def _():
    baza_gotowa()
    U = uzytkownik_klasa()
    a, b = U(login="x1", rola="analityk"), U(login="x2", rola="analityk")
    a.ustaw_haslo("haslo-testowe-12"); b.ustaw_haslo("haslo-testowe-12")
    zgodne = (
        "haslo-testowe-12" not in a.skrot_hasla and "$" in a.skrot_hasla and len(a.skrot_hasla) > 50
        and a.skrot_hasla != b.skrot_hasla and a.sprawdz_haslo("haslo-testowe-12") and not a.sprawdz_haslo("haslo-testowe-13")
    )
    return zgodne, a.skrot_hasla[:24] + "…"


@sprawdzenie(1, "ma_role(): rola analityk spelnia analityk i kierownik, nie kierownika")
def _():
    U = uzytkownik_klasa()
    u = U(login="x3", rola="analityk")
    zgodne = u.ma_role("analityk") and u.ma_role("kierownik", "analityk") and not u.ma_role("kierownik") and not u.ma_role()
    return zgodne, (u.ma_role("analityk"), u.ma_role("kierownik"))


@sprawdzenie(1, "is_active: konto z aktywne=False jest nieaktywne")
def _():
    U = uzytkownik_klasa()
    a, b = U(login="x4", rola="analityk", aktywne=True), U(login="x5", rola="analityk", aktywne=False)
    return a.is_active is True and b.is_active is False, (a.is_active, b.is_active)


@sprawdzenie(1, "Raport.autor_id: klucz obcy do uzytkownik.id, dopuszcza NULL")
def _():
    m = modele()
    kolumna = m.Raport.__table__.columns.get("autor_id")
    if kolumna is None:
        return False, "brak kolumny autor_id w modelu Raport"
    cele = {k.target_fullname for k in kolumna.foreign_keys}
    zgodne = cele == {"uzytkownik.id"} and kolumna.nullable and hasattr(m.Raport, "autor")
    return zgodne, (sorted(cele), "NULL dozwolony" if kolumna.nullable else "NOT NULL")


@sprawdzenie(1, "Klucz obcy autor_id ma nazwe w bazie (wymog trybu wsadowego SQLite)")
def _():
    definicja = w_kontekscie(lambda: sql("SELECT sql FROM sqlite_master WHERE name = 'raport'").scalar()) or ""
    dopasowanie = re.search(r"CONSTRAINT\s+(\w+)\s+FOREIGN KEY\s*\(\s*autor_id\s*\)", definicja)
    return bool(dopasowanie), dopasowanie.group(1) if dopasowanie else "brak nazwanego ograniczenia"


@sprawdzenie(1, "Raport bez autora zapisuje sie dalej (autor_id = NULL)")
def _():
    def proba():
        sql("INSERT INTO raport (rok, region, uwagi) VALUES (2030, 'DE', 'bez autora')")
        baza().session.commit()
        return sql("SELECT autor_id FROM raport WHERE rok = 2030 AND region = 'DE'").scalar()

    bez_autora = w_kontekscie(proba)
    return bez_autora is None, bez_autora


@sprawdzenie(1, "Co najmniej cztery migracje i jedna glowa; modele zgodne z migracjami")
def _():
    baza_gotowa()
    from alembic.autogenerate import compare_metadata
    from alembic.config import Config
    from alembic.migration import MigrationContext
    from alembic.script import ScriptDirectory

    konfig = Config()
    konfig.set_main_option("script_location", str(KORZEN / "migrations"))
    skrypty = ScriptDirectory.from_config(konfig)
    rewizje, glowy = len(list(skrypty.walk_revisions())), len(skrypty.get_heads())
    db = baza()

    def roznice():
        with db.engine.connect() as polaczenie:
            return compare_metadata(MigrationContext.configure(polaczenie), db.metadata)

    with cisza():
        wynik = w_kontekscie(roznice)
    return rewizje >= 4 and glowy == 1 and not wynik, (f"{rewizje} rewizji", f"{len(wynik)} roznic")


@sprawdzenie(1, "Polecenie flask create-user tworzy konto z rola i skrotem hasla")
def _():
    baza_gotowa()
    wymagana_aplikacja()
    if "create-user" not in STAN["aplikacja"].cli.commands:
        return False, "polecenie create-user niezarejestrowane"
    wynik = STAN["aplikacja"].test_cli_runner().invoke(
        args=["create-user", "tester", "--role", "kierownik"], input="bardzo-dlugie-haslo-1\nbardzo-dlugie-haslo-1\n")
    U = uzytkownik_klasa()
    konto = w_kontekscie(lambda: baza().session.scalar(baza().select(U).where(U.login == "tester")))
    zgodne = konto is not None and konto.rola == "kierownik" and "bardzo-dlugie-haslo-1" not in konto.skrot_hasla \
        and w_kontekscie(lambda: baza().session.scalar(baza().select(U).where(U.login == "tester")).sprawdz_haslo("bardzo-dlugie-haslo-1"))
    return zgodne, wynik.output.strip().splitlines()[-1][:40] if wynik.output.strip() else "brak komunikatu"


@sprawdzenie(1, "create-user: duplikat loginu i haslo krotsze niz 12 znakow sa odrzucone")
def _():
    baza_gotowa()
    wymagana_aplikacja()
    if "create-user" not in STAN["aplikacja"].cli.commands:
        return False, "polecenie create-user niezarejestrowane"
    uruchom = STAN["aplikacja"].test_cli_runner().invoke
    duplikat = uruchom(args=["create-user", "tester"], input="inne-dlugie-haslo-2\ninne-dlugie-haslo-2\n")
    krotkie = uruchom(args=["create-user", "krotkiehaslo"], input="abc\nabc\n")
    U = uzytkownik_klasa()
    zapisano = w_kontekscie(lambda: baza().session.scalar(baza().select(U).where(U.login == "krotkiehaslo")))
    zgodne = duplikat.exit_code != 0 and "już istnieje" in duplikat.output and krotkie.exit_code != 0 and "12" in krotkie.output and zapisano is None
    return zgodne, (duplikat.exit_code, krotkie.exit_code)


# ------------------------------------------------------------------ zadanie 2

@sprawdzenie(2, "LoginManager: login_view, komunikat, session_protection, user_loader")
def _():
    wymagana_aplikacja()
    from app.extensions import login_manager

    zgodne = (
        login_manager.login_view == "auth.logowanie" and bool(login_manager.login_message)
        and login_manager.session_protection == "strong" and login_manager._user_callback is not None
    )
    return zgodne, (login_manager.login_view, login_manager.session_protection, "user_loader" if login_manager._user_callback else "brak user_loader")


@sprawdzenie(2, "LogowanieForm: pola login, haslo (PasswordField), zapamietaj, zaloguj")
def _():
    from wtforms import PasswordField

    if not (KORZEN / "app" / "forms.py").is_file():
        raise Brak("brak pliku app/forms.py")
    forms = importlib.import_module("app.forms")
    klasa = getattr(forms, "LogowanieForm", None)
    if klasa is None:
        raise Brak("brak klasy LogowanieForm")
    wymagana_aplikacja()
    with STAN["aplikacja"].test_request_context("/logowanie"):
        f = klasa()
        pola = [n for n in ("login", "haslo", "zapamietaj", "zaloguj") if n in f._fields]
        zgodne = len(pola) == 4 and isinstance(f.haslo, PasswordField)
    return zgodne, pola


@sprawdzenie(2, "GET /logowanie: formularz z tokenem CSRF i polem hasla typu password")
def _():
    baza_gotowa()
    odp = klient_goscia().get("/logowanie")
    html = tresc(odp)
    zgodne = odp.status_code == 200 and 'name="csrf_token"' in html and re.search(r'<input[^>]*name="haslo"[^>]*type="password"|<input[^>]*type="password"[^>]*name="haslo"', html) is not None
    return zgodne, odp.status_code


@sprawdzenie(2, "Bledne haslo i nieznany login: 401 i ten sam komunikat")
def _():
    konta()
    k = klient_goscia()
    a = zaloguj(k, "anna", "zle-haslo-123")
    b = zaloguj(k, "nie-istnieje", "cokolwiek-12345")
    zgodne = a.status_code == 401 and b.status_code == 401 and KOMUNIKAT_BLEDU in tresc(a) and KOMUNIKAT_BLEDU in tresc(b)
    return zgodne, (a.status_code, b.status_code)


@sprawdzenie(2, "Poprawne dane: 303, domyslny adres powrotu / oraz ciasteczko sesji HttpOnly")
def _():
    konta()
    k = klient_goscia()
    odp = zaloguj(k, "anna", HASLA["anna"])
    ciastka = " ".join(odp.headers.getlist("Set-Cookie"))
    zgodne = odp.status_code == 303 and lokalizacja(odp) == "/" and "session=" in ciastka and "HttpOnly" in ciastka
    return zgodne, (odp.status_code, lokalizacja(odp))


@sprawdzenie(2, "Po zalogowaniu menu pokazuje login i role: anna (analityk)")
def _():
    konta()
    dane_poczatkowe()
    k = klient_goscia()
    zaloguj(k, "anna", HASLA["anna"])
    html = tresc(k.get("/kpi"))
    return "anna (analityk)" in html and "Wyloguj" in html, "login, rola i przycisk Wyloguj" if "anna (analityk)" in html else "brak loginu w menu"


@sprawdzenie(2, "Adres powrotu: tylko sciezki wzgledne (next=/kpi tak; obcy host, //, \\\\, javascript: nie)")
def _():
    konta()
    przypadki = [("/raporty/2026", "/raporty/2026"), ("/kpi%3Fregion%3DPL", "/kpi?region=PL"), ("https://zly.example/panel", "/"),
                 ("//zly.example/panel", "/"), ("%5C%5Czly.example", "/"), ("kpi", "/"), ("javascript:alert(1)", "/")]
    wyniki = []
    for nastepny, oczekiwany in przypadki:
        odp = zaloguj(klient_goscia(), "anna", HASLA["anna"], nastepny=nastepny)
        wyniki.append((lokalizacja(odp), oczekiwany))
    zle = [w for w in wyniki if w[0] != w[1]]
    return not zle, f"{len(wyniki) - len(zle)}/{len(wyniki)} zgodnych" if zle else "wszystkie zgodne"


@sprawdzenie(2, "Konto nieaktywne (aktywne=False) nie moze sie zalogowac")
def _():
    konta()
    odp = zaloguj(klient_goscia(), "nieaktywny", HASLA["nieaktywny"])
    return odp.status_code == 401 and KOMUNIKAT_BLEDU in tresc(odp), odp.status_code


@sprawdzenie(2, "POST /logowanie bez tokenu CSRF: 400")
def _():
    konta()
    odp = klient_goscia().post("/logowanie", data={"login": "anna", "haslo": HASLA["anna"]})
    return odp.status_code == 400, odp.status_code


@sprawdzenie(2, "Opcja zapamietaj: ciasteczko remember_token")
def _():
    konta()
    odp = zaloguj(klient_goscia(), "anna", HASLA["anna"], zapamietaj=True)
    ciastka = " ".join(odp.headers.getlist("Set-Cookie"))
    return "remember_token=" in ciastka, "remember_token" if "remember_token=" in ciastka else "brak ciasteczka"


@sprawdzenie(2, "Wylogowanie: GET daje 405, POST bez tokenu 400, POST z tokenem 303")
def _():
    konta()
    dane_poczatkowe()
    k = klient_goscia()
    zaloguj(k, "anna", HASLA["anna"])
    a = k.get("/wylogowanie").status_code
    b = k.post("/wylogowanie").status_code
    c = k.post("/wylogowanie", data={"csrf_token": token(k, "/kpi")})
    return (a, b, c.status_code) == (405, 400, 303), (a, b, c.status_code)


@sprawdzenie(2, "Po wylogowaniu sesja jest zakonczona: menu pokazuje odsylacz Zaloguj")
def _():
    konta()
    dane_poczatkowe()
    k = klient_goscia()
    zaloguj(k, "anna", HASLA["anna"])
    k.post("/wylogowanie", data={"csrf_token": token(k, "/kpi")})
    html = tresc(k.get("/logowanie"))
    return "anna (analityk)" not in html and ">Zaloguj<" in html, "gosc" if "anna (analityk)" not in html else "sesja nadal aktywna"


@sprawdzenie(2, "Podrobione ciasteczko sesji nie loguje (zmieniony podpis)")
def _():
    konta()
    k = klient_goscia()
    zaloguj(k, "anna", HASLA["anna"])
    ciastko = k.get_cookie("session")
    if ciastko is None:
        return False, "brak ciasteczka sesji"
    k2 = klient_goscia()
    k2.set_cookie("session", ciastko.value[:-3] + ("AAA" if not ciastko.value.endswith("AAA") else "BBB"))
    html = tresc(k2.get("/logowanie"))
    return "anna (analityk)" not in html, "gosc"


@sprawdzenie(2, "Czas odpowiedzi na nieistniejace konto zblizony do istniejacego (skrot atrapy)")
def _():
    konta()

    def czas(login, powtorzen=3):
        k = klient_goscia()
        wyniki, kody = [], set()
        for _ in range(powtorzen):
            t = token(k, "/logowanie")
            start = time.perf_counter()
            odp = k.post("/logowanie", data={"login": login, "haslo": "zle-haslo-9999", "csrf_token": t})
            wyniki.append((time.perf_counter() - start) * 1000)
            kody.add(odp.status_code)
        return statistics.median(wyniki), kody

    (znane, kody_a), (nieznane, kody_b) = czas("anna"), czas("nie-istnieje")
    zgodne = kody_a == kody_b == {401} and nieznane >= 0.5 * znane
    return zgodne, f"{znane:.0f} ms / {nieznane:.0f} ms" if kody_a == kody_b == {401} else f"kody {sorted(kody_a)}/{sorted(kody_b)}"


# ------------------------------------------------------------------ zadanie 3

@sprawdzenie(3, "Gosc: GET /kpi i /raporty/2027 przekierowuja na /logowanie z adresem powrotu")
def _():
    konta()
    k = klient_goscia()
    a, b = k.get("/kpi"), k.get("/raporty/2027")
    zgodne = a.status_code == 302 and "/logowanie" in lokalizacja(a) and "next=" in lokalizacja(a) and b.status_code == 302
    return zgodne, (a.status_code, lokalizacja(a)[:30])


@sprawdzenie(3, "Gosc: /api/kpi oraz /api/v2/raporty zwracaja 401 i dokument JSON")
def _():
    konta()
    k = klient_goscia()
    a, b = k.get("/api/kpi"), k.get("/api/v2/raporty?rok=2027")
    dane = a.get_json(silent=True) or {}
    zgodne = a.status_code == 401 and b.status_code == 401 and dane.get("kod") == 401 and bool(dane.get("blad"))
    return zgodne, (a.status_code, b.status_code, a.mimetype)


@sprawdzenie(3, "Strona startowa / jest publiczna, a panel /kpi wymaga logowania")
def _():
    konta()
    k = klient_goscia()
    start, panel = k.get("/").status_code, k.get("/kpi").status_code
    return (start, panel) == (200, 302), (start, panel)


@sprawdzenie(3, "Strona startowa dla goscia: odsylacz do logowania, bez powitania i bez listy odsylaczy")
def _():
    konta()
    html = tresc(klient_goscia().get("/"))
    tresc_glowna = html.split("<main>")[1] if "<main>" in html else ""
    zgodne = "/logowanie" in tresc_glowna and "Witaj," not in tresc_glowna and "<li>" not in tresc_glowna
    return zgodne, ("/logowanie" in tresc_glowna, "Witaj," in tresc_glowna)


@sprawdzenie(3, "Strona startowa po zalogowaniu: powitanie z rola i liczba odsylaczy zalezna od roli (1, 2, 3)")
def _():
    wynik = []
    for login, rola in (("ewa", "czytelnik"), ("anna", "analityk"), ("marek", "kierownik")):
        html = tresc(klient_dla(login).get("/"))
        glowna = html.split("<main>")[1] if "<main>" in html else ""
        powitanie = f"Witaj, {login}. Twoja rola: {rola}." in glowna
        wynik.append((powitanie, glowna.count("<li>")))
    return wynik == [(True, 1), (True, 2), (True, 3)], wynik


@sprawdzenie(3, "Czytelnik: /kpi 200, /raporty/nowy 403, /wczytaj 403")
def _():
    k = klient_dla("ewa")
    wynik = (k.get("/kpi").status_code, k.get("/raporty/nowy").status_code, k.get("/wczytaj").status_code)
    return wynik == (200, 403, 403), wynik


@sprawdzenie(3, "Analityk: /raporty/nowy 200, /wczytaj 403; kierownik: oba 200")
def _():
    a, m = klient_dla("anna"), klient_dla("marek")
    wynik = (a.get("/raporty/nowy").status_code, a.get("/wczytaj").status_code, m.get("/raporty/nowy").status_code, m.get("/wczytaj").status_code)
    return wynik == (200, 403, 200, 200), wynik


@sprawdzenie(3, "Dekorator roli zachowuje nazwy punktow koncowych (functools.wraps)")
def _():
    wymagana_aplikacja()
    punkty = {r.endpoint for r in STAN["aplikacja"].url_map.iter_rules()}
    widoki = STAN["aplikacja"].view_functions
    opakowane = [n for n in ("panel.nowy_raport", "panel.wczytaj") if hasattr(widoki.get(n), "__wrapped__")]
    zgodne = {"panel.nowy_raport", "panel.wczytaj", "panel.kpi"} <= punkty and "opakowany" not in punkty and len(opakowane) == 2
    return zgodne, "widoki opakowane, nazwy zachowane" if zgodne else (f"opakowane: {len(opakowane)}/2", "opakowany" if "opakowany" in punkty else "nazwy ok")


@sprawdzenie(3, "Strona bledu 403 z szablonu zawiera opis i zachowuje uklad strony")
def _():
    k = klient_dla("ewa")
    odp = k.get("/wczytaj")
    html = tresc(odp)
    zgodne = odp.status_code == 403 and "<h1>403</h1>" in html and "<nav>" in html
    return zgodne, odp.status_code


@sprawdzenie(3, "Zapis raportu przez analityka: autor_id = identyfikator zalogowanego uzytkownika")
def _():
    id_jana = konta()["jan"]
    k = klient_dla("jan")
    odp = k.post("/raporty/nowy", data={"rok": "2027", "region": "PL", "uwagi": "raport jana", "csrf_token": token(k, "/raporty/nowy")})
    autor = w_kontekscie(lambda: sql("SELECT autor_id FROM raport WHERE rok = 2027 AND region = 'PL'").scalar())
    return odp.status_code == 303 and autor == id_jana, (odp.status_code, autor)


def id_raportu(rok, region):
    return w_kontekscie(lambda: sql(f"SELECT id FROM raport WHERE rok = {int(rok)} AND region = '{region}'").scalar())


@sprawdzenie(3, "Szczegoly raportu: autor 200, kierownik 200, inny analityk 404")
def _():
    rid = id_raportu(2027, "PL")
    if rid is None:
        return False, "brak raportu 2027 PL (poprzednie sprawdzenie)"
    wynik = (klient_dla("jan").get(f"/raporty/{rid}/szczegoly").status_code,
             klient_dla("marek").get(f"/raporty/{rid}/szczegoly").status_code,
             klient_dla("anna").get(f"/raporty/{rid}/szczegoly").status_code)
    return wynik == (200, 200, 404), wynik


@sprawdzenie(3, "Cudzy raport i raport nieistniejacy daja ta sama odpowiedz 404")
def _():
    rid = id_raportu(2027, "PL")
    wlasny = klient_dla("jan").get(f"/raporty/{rid}/szczegoly").status_code
    k = klient_dla("anna")
    a, b = k.get(f"/raporty/{rid}/szczegoly"), k.get("/raporty/99999/szczegoly")
    bez_tokenu = lambda odp: re.sub(r'(name="csrf_token"[^>]*value=")[^"]+', r"\1X", tresc(odp))   # token zmienia się z czasem
    zgodne = wlasny == 200 and a.status_code == b.status_code == 404 and bez_tokenu(a) == bez_tokenu(b)
    return zgodne, (f"autor {wlasny}", a.status_code, b.status_code)


@sprawdzenie(3, "Gosc: szczegoly raportu przekierowuja na logowanie, a nie na 404")
def _():
    rid = id_raportu(2027, "PL")
    odp = klient_goscia().get(f"/raporty/{rid}/szczegoly")
    return odp.status_code == 302 and "/logowanie" in lokalizacja(odp), (odp.status_code, lokalizacja(odp)[:24])


@sprawdzenie(3, "Menu zalezy od roli: czytelnik bez odsylaczy, analityk z Nowy raport, kierownik z obydwoma")
def _():
    def odsylacze(login):
        html = tresc(klient_dla(login).get("/kpi"))
        return ("Nowy raport" in html, "Wczytanie zbioru" in html)

    wynik = (odsylacze("ewa"), odsylacze("anna"), odsylacze("marek"))
    return wynik == ((False, False), (True, False), (True, True)), wynik


@sprawdzenie(3, "Po przekierowaniu z /raporty/nowy logowanie wraca na ten adres")
def _():
    konta()
    k = klient_goscia()
    odp = k.get("/raporty/nowy")
    m = re.search(r"next=([^&]+)", lokalizacja(odp))
    if odp.status_code != 302 or not m:
        return False, (odp.status_code, lokalizacja(odp)[:30])
    from urllib.parse import unquote

    powrot = zaloguj(k, "anna", HASLA["anna"], nastepny=unquote(m.group(1)))
    return lokalizacja(powrot) == "/raporty/nowy", (powrot.status_code, lokalizacja(powrot))


# --------------------------------------------------------------------- raport

def main():
    STAN["aplikacja"], STAN["uklad"] = zaladuj_aplikacje()
    zastosuj_migracje()

    print("Weryfikacja cwiczen 7")
    print(f"Katalog: {KORZEN}")
    print(f"Uklad aplikacji: {STAN['uklad']}")
    print(f"Baza tymczasowa: migracje {'zastosowane' if STAN['migracje'] == 'ok' else 'niezastosowane (' + str(STAN['migracje']) + ')'}")
    razem = {}
    biezace = None
    for numer, opis, funkcja in SPRAWDZENIA:
        if numer != biezace:
            print("-" * 74)
            biezace = numer
        try:
            zgodne, szczegol = funkcja()
        except Exception as blad:  # noqa: BLE001 — każdy wyjątek to wynik niezgodny
            zgodne = False
            szczegol = str(blad) if isinstance(blad, Brak) else f"{type(blad).__name__}: {blad}"
        zgodne = bool(zgodne)
        szczegol = str(szczegol).replace("\n", " ")[:40]
        print(f"[{'OK  ' if zgodne else 'BLAD'}] Z{numer} {opis:78.78s} {szczegol}")
        razem.setdefault(numer, []).append(zgodne)
    print("-" * 74)
    for numer in sorted(razem):
        print(f"Zadanie {numer}: {sum(razem[numer])}/{len(razem[numer])}")
    zgodne = sum(sum(w) for w in razem.values())
    wszystkie = sum(len(w) for w in razem.values())
    print(f"Sprawdzenia zakonczone powodzeniem: {zgodne}/{wszystkie}")
    shutil.rmtree(KATALOG_TYMCZASOWY, ignore_errors=True)
    return 0 if zgodne == wszystkie else 1


if __name__ == "__main__":
    sys.exit(main())
