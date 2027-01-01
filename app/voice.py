import asyncio
import logging

from tac.channels.voice.conversation_relay.twiml import generate_twiml
from tac.models.voice import VoiceTwiMLOptionsConversationRelay
from twilio.http.http_client import TwilioHttpClient
from twilio.request_validator import RequestValidator
from twilio.rest import Client


def twiml(cfg, session):
    return generate_twiml(
        cfg.socket,
        VoiceTwiMLOptionsConversationRelay(
            action_url=cfg.public_base_url + "/voice/done",
            welcome_greeting=session.greeting,
            language="en-US",
            tts_provider="ElevenLabs",
            voice=session.character.voice + "-v4-0.35_0.8",
            interruptible="speech",
            welcome_greeting_interruptible="speech",
            report_input_during_agent_speech="speech",
            hints=",".join(
                [session.character.name] + [r.name for r in session.park.values()][:10]
            ),
            custom_parameters={"session": session.id},
        ),
    )


class Voice:
    def __init__(self, cfg, transport=None):
        self.cfg = cfg
        logger = logging.getLogger("toonline.provider")
        logger.setLevel(logging.WARNING)
        self.client = Client(
            cfg.twilio_account_sid,
            cfg.twilio_auth_token,
            http_client=transport
            or TwilioHttpClient(timeout=10, logger=logger, max_retries=0),
        )

    async def dial(self, session, number):
        call = await asyncio.to_thread(
            self.client.calls.create,
            to=number,
            from_=self.cfg.twilio_phone_number,
            twiml=twiml(self.cfg, session),
            status_callback=self.cfg.public_base_url + "/voice/status",
            status_callback_event=["initiated", "ringing", "answered", "completed"],
            status_callback_method="POST",
            timeout=25,
            time_limit=240,
            record=False,
        )
        return call.sid


def signed(cfg, request, form=None):
    if not cfg.live or request.url.query:
        return False
    url = cfg.socket if form is None else cfg.public_base_url + request.url.path
    return RequestValidator(cfg.twilio_auth_token).validate(
        url, {} if form is None else form, request.headers.get("x-twilio-signature", "")
    )
