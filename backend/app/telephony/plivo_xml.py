"""Plivo XML response builders for incoming streams, call transfers, and fallback messages."""

from xml.sax.saxutils import escape


def build_stream_xml(
    ws_url: str,
    status_callback_url: str = "",
    max_duration_seconds: int = 600,
    content_type: str = "audio/x-mulaw;rate=8000",
) -> str:
    """Generate Plivo XML that opens a bidirectional WebSocket audio stream."""
    escaped_ws = escape(ws_url)
    status_attr = (
        f' statusCallbackUrl="{escape(status_callback_url)}" statusCallbackMethod="POST"'
        if status_callback_url
        else ""
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Response>\n"
        f'  <Stream bidirectional="true" keepCallAlive="true" '
        f'contentType="{escape(content_type)}" '
        f'streamTimeout="{int(max_duration_seconds)}"{status_attr}>'
        f"{escaped_ws}</Stream>\n"
        "</Response>"
    )


def build_transfer_dial_xml(
    transfer_number: str,
    caller_id: str,
    announcement: str = "Connecting you to our college admissions representative. Please hold.",
    action_url: str = "",
) -> str:
    """Generate Plivo XML to transfer an active call to a human representative via <Dial>."""
    action_attr = f' action="{escape(action_url)}" method="POST"' if action_url else ""
    caller_attr = f' callerId="{escape(caller_id)}"' if caller_id else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Response>\n"
        f"  <Speak>{escape(announcement)}</Speak>\n"
        f'  <Dial timeout="30"{caller_attr}{action_attr}>\n'
        f"    <Number>{escape(transfer_number)}</Number>\n"
        "  </Dial>\n"
        "</Response>"
    )


def build_hangup_speak_xml(message: str) -> str:
    """Generate Plivo XML to speak a short notice and politely hang up."""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<Response>\n"
        f"  <Speak>{escape(message)}</Speak>\n"
        "  <Hangup reason=\"rejected\"/>\n"
        "</Response>"
    )
