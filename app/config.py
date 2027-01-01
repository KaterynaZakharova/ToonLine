import re

from pydantic_settings import BaseSettings, SettingsConfigDict

PHONE = r"^\+[1-9][0-9]{7,14}$"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", hide_input_in_errors=True
    )
    admin_password: str = ""
    live: bool = False
    public_base_url: str = "https://localhost"
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_phone_number: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    demo_code: str = ""
    identity_key: str = ""
    database_url: str = "sqlite:///toonline.db"
    allowed_numbers: str = ""

    @property
    def socket(self):
        return self.public_base_url.replace("https://", "wss://") + "/voice/relay"

    def check(self):
        if self.live and not (
            re.fullmatch("https://[a-zA-Z0-9.-]+", self.public_base_url)
            and self.public_base_url != "https://localhost"
            and re.fullmatch(PHONE, self.twilio_phone_number)
            and self.twilio_account_sid
            and self.twilio_auth_token
            and self.gemini_api_key.strip()
            and self.gemini_model.strip()
            and len(self.demo_code) >= 10
            and len(self.identity_key) >= 32
        ):
            raise RuntimeError("Incomplete live settings. See .env.example.")
