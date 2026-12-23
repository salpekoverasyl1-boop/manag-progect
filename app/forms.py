from flask_wtf import FlaskForm
from wtforms import BooleanField, PasswordField, StringField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, Length


REQUIRED = "Заполните это поле."


def strip(value):
    return value.strip() if value else value


def normalize_email(value):
    """Почта хранится без пробелов и в нижнем регистре, так же её и ищем."""
    return value.strip().lower() if value else value


class LoginForm(FlaskForm):
    username = StringField("Логин или почта", validators=[DataRequired(REQUIRED)])
    password = PasswordField("Пароль", validators=[DataRequired(REQUIRED)])
    remember = BooleanField("Запомнить меня")
    submit = SubmitField("Войти")


class RegisterForm(FlaskForm):
    username = StringField(
        "Логин",
        filters=[strip],
        validators=[DataRequired(REQUIRED), Length(3, 64, message="Логин должен быть от 3 до 64 символов.")],
    )
    email = StringField(
        "Почта",
        filters=[normalize_email],
        validators=[
            DataRequired(REQUIRED),
            Email("Проверьте адрес почты."),
            Length(max=120, message="Почта должна быть не длиннее 120 символов."),
        ],
    )
    password = PasswordField(
        "Пароль",
        validators=[DataRequired(REQUIRED), Length(min=6, message="Пароль должен быть не короче 6 символов.")],
    )
    password2 = PasswordField(
        "Повторите пароль",
        validators=[DataRequired(REQUIRED), EqualTo("password", message="Пароли не совпадают")],
    )
    submit = SubmitField("Создать аккаунт")
