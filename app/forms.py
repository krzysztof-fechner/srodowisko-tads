from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField, FileRequired
from wtforms import BooleanField, IntegerField, SelectField, SubmitField, TextAreaField, PasswordField, StringField
from wtforms.validators import InputRequired, Length, NumberRange, Optional, ValidationError

ROK_MIN, ROK_MAX = 2020, 2030

class FormularzBazowy(FlaskForm):
    class Meta:
        locales = ["pl"]
class LogowanieForm(FormularzBazowy):
    login = StringField("Login", validators=[InputRequired(message="Podaj login")])
    haslo = PasswordField("Hasło", validators=[InputRequired(message="Podaj hasło")])
    zapamietaj = BooleanField("Zapamiętaj mnie")
    zaloguj = SubmitField("Zaloguj")

class FiltrForm(FormularzBazowy):
    class Meta:
        csrf = False

    region = SelectField("Region", validators=[Optional()])
    rok = IntegerField(
        "Rok",
        validators=[
            Optional(),
            NumberRange(min=ROK_MIN, max=ROK_MAX, message="Zakres 2020-2030"),
        ],
    )

class RaportForm(FormularzBazowy):
    rok = IntegerField(
        "Rok obrachunkowy",
        validators=[
            InputRequired(message="Pole jest wymagane"),
            NumberRange(min=ROK_MIN, max=ROK_MAX, message="Zakres 2020-2030"),
        ],
    )
    region = SelectField("Region", validators=[InputRequired(message="Pole jest wymagane")])
    szczegoly = BooleanField("Dołącz pozycje szczegółowe")
    uwagi = TextAreaField(
        "Uwagi",
        validators=[Optional(), Length(max=200, message="Najwyżej 200 znaków")],
    )
    zapisz = SubmitField("Zapisz raport")

    def __init__(self, *args, istniejace=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.istniejace = set(istniejace)

    def validate_rok(self, pole):
        if (pole.data, self.region.data) in self.istniejace:
            raise ValidationError("Raport za ten rok i region już istnieje")

class ZbiorForm(FormularzBazowy):
    plik = FileField(
        "Zbiór zamówień (CSV)",
        validators=[
            FileRequired(message="Wskaż plik do wczytania"),
            FileAllowed(["csv"], message="Dopuszczalny jest wyłącznie format CSV"),
        ],
    )
    wczytaj = SubmitField("Wczytaj zbiór")