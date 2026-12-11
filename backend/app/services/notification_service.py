"""Doctor notification dispatcher (Dashboard feed + optional Webhook + optional Plivo SMS)."""

import asyncio
import logging
from typing import Any, Dict, List

import httpx

from app.config import Settings
from app.database.repository import DatabaseRepository
from app.security.sanitizer import mask_phone_number

logger = logging.getLogger(__name__)

try:
    import plivo
except ImportError:  # pragma: no cover
    plivo = None


class DoctorNotificationService:
    """Notifies doctors immediately whenever an appointment is booked, rescheduled, or cancelled."""

    def __init__(self, settings: Settings, repo: DatabaseRepository):
        self.settings = settings
        self.repo = repo
        self._plivo_client = None
        if not settings.use_mock_providers and settings.has_plivo_credentials and plivo is not None:
            self._plivo_client = plivo.RestClient(settings.plivo_auth_id, settings.plivo_auth_token)

    async def notify_appointment_event(
        self,
        event_type: str,
        doctor: Dict[str, Any],
        patient: Dict[str, Any],
        appointment: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        """Persist dashboard notification and optionally dispatch webhook / Plivo SMS."""
        booking_code = appointment.get("booking_code", "")
        apt_date = appointment.get("appointment_date", "")
        apt_time = appointment.get("appointment_time", "")
        reason = appointment.get("visit_reason", "")
        patient_name = patient.get("full_name", "Patient")
        patient_masked = patient.get("phone_masked") or mask_phone_number(patient.get("phone_number", ""))

        title = f"{event_type.replace('_', ' ').title()}: {booking_code}"
        message = (
            f"Patient {patient_name} ({patient_masked}) for {doctor['name']} on "
            f"{apt_date} at {apt_time}. Reason: {reason}."
        )

        created: List[Dict[str, Any]] = []

        # 1. Always create in-app Doctor Desk / Dashboard notification
        dash_notif = await self.repo.create_doctor_notification(
            {
                "clinic_id": doctor.get("clinic_id"),
                "doctor_id": doctor["id"],
                "appointment_id": appointment.get("id"),
                "channel": "dashboard",
                "delivery_status": "sent",
                "title": title,
                "message": message,
            }
        )
        created.append(dash_notif)

        # 2. Optional Webhook notification
        if self.settings.doctor_notify_webhook_url:
            status = "sent"
            try:
                async with httpx.AsyncClient(timeout=5.0) as client:
                    resp = await client.post(
                        self.settings.doctor_notify_webhook_url,
                        json={
                            "event": event_type,
                            "booking_code": booking_code,
                            "doctor_id": doctor["id"],
                            "doctor_name": doctor["name"],
                            "patient_name": patient_name,
                            "patient_phone_masked": patient_masked,
                            "appointment_date": apt_date,
                            "appointment_time": apt_time,
                            "visit_reason": reason,
                        },
                    )
                    if resp.status_code >= 400:
                        status = "failed"
            except Exception as exc:
                logger.warning("Doctor webhook notification failed: %s", exc)
                status = "failed"

            created.append(
                await self.repo.create_doctor_notification(
                    {
                        "clinic_id": doctor.get("clinic_id"),
                        "doctor_id": doctor["id"],
                        "appointment_id": appointment.get("id"),
                        "channel": "webhook",
                        "delivery_status": status,
                        "title": title,
                        "message": message,
                    }
                )
            )

        # 3. Optional Plivo SMS notification (only when explicitly enabled via env)
        notify_phone = doctor.get("notify_phone")
        if (
            self.settings.enable_plivo_sms_notifications
            and notify_phone
            and self._plivo_client is not None
            and self.settings.plivo_phone_number
        ):
            sms_status = "sent"
            try:
                await asyncio.to_thread(
                    lambda: self._plivo_client.messages.create(
                        src=self.settings.plivo_phone_number,
                        dst=notify_phone,
                        text=f"[{self.settings.active_clinic_name}] {title}: {message}",
                    )
                )
            except Exception as exc:
                logger.warning("Doctor SMS notification failed: %s", exc)
                sms_status = "failed"

            created.append(
                await self.repo.create_doctor_notification(
                    {
                        "clinic_id": doctor.get("clinic_id"),
                        "doctor_id": doctor["id"],
                        "appointment_id": appointment.get("id"),
                        "channel": "sms",
                        "delivery_status": sms_status,
                        "title": title,
                        "message": message,
                    }
                )
            )

        if appointment.get("id"):
            await self.repo.update_appointment(appointment["id"], {"doctor_notified": True})

        return created
