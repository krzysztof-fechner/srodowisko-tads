from pathlib import Path
import click
from .extensions import db
from .models import Uzytkownik
from .services import wczytaj_zbior

DOZWOLONE_ROLE = ("czytelnik", "analityk", "kierownik")
MIN_DLUGOSC_HASLA = 12


def zarejestruj_polecenia(app):
    @app.cli.command("load-orders")
    @click.argument("sciezka", default="dane/zamowienia.csv")
    def load_orders(sciezka):
        plik = Path(sciezka)
        if not plik.is_file():
            raise click.ClickException(f"Nie znaleziono pliku: {sciezka}")
        try:
            with plik.open("rb") as strumien:
                liczba = wczytaj_zbior(strumien)
        except ValueError as blad:
            raise click.ClickException(str(blad)) from blad
        click.echo(f"Wczytano {liczba} zamówień")

    @app.cli.command("create-user")
    @click.argument("login")
    @click.option(
        "--role",
        type=click.Choice(DOZWOLONE_ROLE),
        default="analityk",
        help="Rola użytkownika",
    )
    @click.password_option()
    def create_user(login, role, password):
        if len(password) < MIN_DLUGOSC_HASLA:
            raise click.ClickException(f"Hasło musi mieć co najmniej {MIN_DLUGOSC_HASLA} znaków")
        istniejacy = db.session.scalar(db.select(Uzytkownik).where(Uzytkownik.login == login))
        if istniejacy is not None:
            raise click.ClickException(f"Konto {login} już istnieje")

        konto = Uzytkownik(login=login, rola=role)
        konto.ustaw_haslo(password)
        db.session.add(konto)
        db.session.commit()
        click.echo(f"Utworzono konto {login} ({role})")