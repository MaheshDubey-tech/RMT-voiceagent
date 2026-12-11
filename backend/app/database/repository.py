"""Database repository supporting Supabase PostgreSQL + pgvector and local voice agent storage."""

import asyncio
import hashlib
import math
import random
import uuid
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Dict, List, Optional

from app.config import Settings, get_settings
from app.security.sanitizer import mask_phone_number, mask_sensitive_text

DEFAULT_COLLEGE_ID = "11111111-1111-1111-1111-111111111111"


def _cosine_similarity(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _generate_slots(start_hhmm: Optional[str], end_hhmm: Optional[str], step_min: int) -> List[str]:
    if not start_hhmm or not end_hhmm:
        return []
    try:
        sh, sm = map(int, start_hhmm.split(":"))
        eh, em = map(int, end_hhmm.split(":"))
    except ValueError:
        return []
    cur = sh * 60 + sm
    end = eh * 60 + em
    slots: List[str] = []
    step = max(10, int(step_min or 15))
    while cur < end:
        slots.append(f"{cur // 60:02d}:{cur % 60:02d}")
        cur += step
    return slots


class DatabaseRepository:
    """Abstract repository interface for clinic reception, doctors, patients, appointments, and RAG."""

    is_mock: bool = False

    async def get_active_college(self) -> Dict[str, Any]:
        raise NotImplementedError

    async def update_college(self, college_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    async def get_agent_settings(self) -> Dict[str, Any]:
        raise NotImplementedError

    async def update_agent_settings(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    # Doctors & Availability
    async def list_doctors(self, active_only: bool = True) -> List[Dict[str, Any]]:
        raise NotImplementedError

    async def get_doctor(self, doctor_id: str) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    async def find_doctors(self, query: str = "") -> List[Dict[str, Any]]:
        raise NotImplementedError

    async def create_doctor(self, data: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    async def update_doctor(self, doctor_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    async def delete_doctor(self, doctor_id: str) -> bool:
        raise NotImplementedError

    async def get_doctor_open_slots(self, doctor_id: str, appointment_date: str) -> Dict[str, Any]:
        raise NotImplementedError

    # Patients & Appointments
    async def upsert_patient(self, data: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    async def list_patients(self, limit: int = 100) -> List[Dict[str, Any]]:
        raise NotImplementedError

    async def create_appointment(self, data: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    async def list_appointments(
        self, date_filter: Optional[str] = None, doctor_id: Optional[str] = None, limit: int = 100
    ) -> List[Dict[str, Any]]:
        raise NotImplementedError

    async def find_appointments(self, phone_or_code: str) -> List[Dict[str, Any]]:
        raise NotImplementedError

    async def update_appointment(self, appointment_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    # Doctor Notifications
    async def create_doctor_notification(self, data: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    async def list_doctor_notifications(self, limit: int = 100) -> List[Dict[str, Any]]:
        raise NotImplementedError

    async def mark_notification_read(self, notification_id: str) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    # Legacy Courses (kept for API compatibility)
    async def list_courses(self, active_only: bool = True) -> List[Dict[str, Any]]:
        raise NotImplementedError

    async def create_course(self, data: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    async def update_course(self, course_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    async def delete_course(self, course_id: str) -> bool:
        raise NotImplementedError

    # FAQs & Knowledge Base
    async def list_faqs(self, active_only: bool = True) -> List[Dict[str, Any]]:
        raise NotImplementedError

    async def create_faq(self, data: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    async def update_faq(self, faq_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    async def delete_faq(self, faq_id: str) -> bool:
        raise NotImplementedError

    async def increment_faq_ask_count(self, faq_id: str) -> None:
        raise NotImplementedError

    async def list_knowledge_documents(self) -> List[Dict[str, Any]]:
        raise NotImplementedError

    async def get_knowledge_document(self, doc_id: str) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    async def create_knowledge_document(self, data: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    async def update_knowledge_document(self, doc_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    async def replace_document_chunks(
        self, document_id: str, college_id: str, chunks: List[Dict[str, Any]]
    ) -> int:
        raise NotImplementedError

    async def search_knowledge_chunks(
        self,
        query_embedding: List[float],
        match_count: int = 5,
        min_similarity: float = 0.25,
        college_id: Optional[str] = None,
        language: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        raise NotImplementedError

    # Calls, Transcripts, Enquiries, Admin, Audit
    async def upsert_call(self, call_data: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    async def get_call_by_uuid(self, call_uuid: str) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    async def list_calls(self, limit: int = 50, status: Optional[str] = None) -> List[Dict[str, Any]]:
        raise NotImplementedError

    async def append_transcript_turn(
        self,
        call_id: str,
        call_uuid: str,
        turn_index: int,
        speaker: str,
        language: str,
        content: str,
        latency_ms: Optional[int] = None,
        retention_days: int = 30,
    ) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    async def get_call_transcripts(self, call_uuid: str) -> List[Dict[str, Any]]:
        raise NotImplementedError

    async def create_enquiry(self, data: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError

    async def list_enquiries(self, limit: int = 50) -> List[Dict[str, Any]]:
        raise NotImplementedError

    async def update_enquiry_status(self, enquiry_id: str, status: str) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    async def get_admin_by_auth_user_id(self, auth_user_id: str) -> Optional[Dict[str, Any]]:
        raise NotImplementedError

    async def log_audit(
        self,
        action: str,
        resource_type: str,
        resource_id: Optional[str] = None,
        actor_email: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
    ) -> None:
        raise NotImplementedError

    async def get_overview_metrics(self) -> Dict[str, Any]:
        raise NotImplementedError

    async def purge_expired_transcripts(self) -> int:
        raise NotImplementedError


class InMemoryRepository(DatabaseRepository):
    """In-memory repository for voice agent development and offline use."""

    is_mock: bool = True

    def __init__(self, settings: Settings):
        self.settings = settings
        now = datetime.now(timezone.utc).isoformat()
        clinic_name = settings.active_clinic_name
        today_str = date.today().isoformat()

        self.colleges: Dict[str, Dict[str, Any]] = {
            DEFAULT_COLLEGE_ID: {
                "id": DEFAULT_COLLEGE_ID,
                "name": clinic_name,
                "short_name": "RMT",
                "tagline": "Strategic marketing and technology partner",
                "description": "Rainbow Media Tech helps businesses grow through digital marketing, creative production, web technology, AI, and automation.",
                "address": "Office No. 213, Dhuri Commerce Plaza, opposite Navghar Bus Stand",
                "city": "Vasai East",
                "state": "Maharashtra",
                "pincode": "401208",
                "directions": "Opposite Navghar Bus Stand",
                "website_url": None,
                "enquiry_email": None,
                "enquiry_phone": "+91 98218 88853",
                "office_hours": "Not specified; confirm with the RMT team",
                "timings": None,
                "accreditation": None,
                "is_active": True,
                "created_at": now,
                "updated_at": now,
            }
        }

        self.doctors: Dict[str, Dict[str, Any]] = {}
        sample_doctors = [
            {
                "id": str(uuid.UUID(int=301)),
                "name": "Dr. Ananya Deshmukh",
                "specialization": "General Physician",
                "qualification": "MBBS, MD (General Medicine)",
                "room_number": "Room 101",
                "consultation_fee_inr": 600,
                "available_days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
                "slot_start": "09:30",
                "slot_end": "13:30",
                "evening_slot_start": "17:00",
                "evening_slot_end": "20:30",
                "slot_duration_minutes": 15,
                "is_present_today": True,
                "availability_status": "available",
                "notify_phone": "+919800000101",
                "notify_email": "dr.ananya@arogyaclinic.example.in",
                "notes": "Handles fever, cold, cough, blood pressure, diabetes, and general health checkups.",
            },
            {
                "id": str(uuid.UUID(int=302)),
                "name": "Dr. Rajesh Kulkarni",
                "specialization": "Pediatrician",
                "qualification": "MBBS, DCH, MD (Pediatrics)",
                "room_number": "Room 102",
                "consultation_fee_inr": 700,
                "available_days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
                "slot_start": "10:00",
                "slot_end": "13:30",
                "evening_slot_start": "17:30",
                "evening_slot_end": "20:00",
                "slot_duration_minutes": 15,
                "is_present_today": True,
                "availability_status": "available",
                "notify_phone": "+919800000102",
                "notify_email": "dr.rajesh@arogyaclinic.example.in",
                "notes": "Child health, infant vaccinations, pediatric fever, and growth consultations.",
            },
            {
                "id": str(uuid.UUID(int=303)),
                "name": "Dr. Meera Nair",
                "specialization": "Dermatologist",
                "qualification": "MBBS, DDVL (Dermatology)",
                "room_number": "Room 103",
                "consultation_fee_inr": 800,
                "available_days": ["Mon", "Wed", "Fri", "Sat"],
                "slot_start": "10:00",
                "slot_end": "13:00",
                "evening_slot_start": "17:00",
                "evening_slot_end": "19:30",
                "slot_duration_minutes": 15,
                "is_present_today": True,
                "availability_status": "in_consultation",
                "notify_phone": "+919800000103",
                "notify_email": "dr.meera@arogyaclinic.example.in",
                "notes": "Skin rashes, allergies, acne, hair fall, and dermatology procedures.",
            },
            {
                "id": str(uuid.UUID(int=304)),
                "name": "Dr. Vikram Joshi",
                "specialization": "Orthopedic Specialist",
                "qualification": "MBBS, MS (Orthopedics)",
                "room_number": "Room 104",
                "consultation_fee_inr": 900,
                "available_days": ["Tue", "Thu", "Sat"],
                "slot_start": "10:30",
                "slot_end": "13:30",
                "evening_slot_start": "17:00",
                "evening_slot_end": "20:00",
                "slot_duration_minutes": 15,
                "is_present_today": False,
                "availability_status": "on_leave",
                "notify_phone": "+919800000104",
                "notify_email": "dr.vikram@arogyaclinic.example.in",
                "notes": "Joint pain, back pain, fractures, and sports injury consultations.",
            },
        ]
        for doc in sample_doctors:
            self.doctors[doc["id"]] = {
                "clinic_id": DEFAULT_COLLEGE_ID,
                "is_active": True,
                "created_at": now,
                "updated_at": now,
                **doc,
            }

        sample_patient_id = str(uuid.UUID(int=401))
        self.patients: Dict[str, Dict[str, Any]] = {
            sample_patient_id: {
                "id": sample_patient_id,
                "clinic_id": DEFAULT_COLLEGE_ID,
                "full_name": "Priya Patil (Sample)",
                "phone_number": "+919876543210",
                "phone_masked": "+91******3210",
                "age": 32,
                "gender": "Female",
                "preferred_language": "en-IN",
                "medical_notes": "Routine annual checkup",
                "consent_given": True,
                "created_at": now,
                "updated_at": now,
            }
        }

        sample_apt_id = str(uuid.UUID(int=501))
        self.appointments: Dict[str, Dict[str, Any]] = {
            sample_apt_id: {
                "id": sample_apt_id,
                "booking_code": "APT-1001",
                "clinic_id": DEFAULT_COLLEGE_ID,
                "doctor_id": str(uuid.UUID(int=301)),
                "doctor_name": "Dr. Ananya Deshmukh",
                "patient_id": sample_patient_id,
                "patient_name": "Priya Patil (Sample)",
                "patient_phone_masked": "+91******3210",
                "call_uuid": None,
                "appointment_date": today_str,
                "appointment_time": "10:00",
                "visit_reason": "Routine blood pressure checkup",
                "status": "booked",
                "preferred_language": "en-IN",
                "doctor_notified": True,
                "created_at": now,
                "updated_at": now,
            }
        }

        self.doctor_notifications: Dict[str, Dict[str, Any]] = {}
        notif_id = str(uuid.UUID(int=601))
        self.doctor_notifications[notif_id] = {
            "id": notif_id,
            "clinic_id": DEFAULT_COLLEGE_ID,
            "doctor_id": str(uuid.UUID(int=301)),
            "doctor_name": "Dr. Ananya Deshmukh",
            "appointment_id": sample_apt_id,
            "channel": "dashboard",
            "delivery_status": "sent",
            "title": "New Appointment APT-1001",
            "message": f"Patient Priya Patil (Sample) booked for {today_str} at 10:00 (Routine blood pressure checkup).",
            "is_read": False,
            "created_at": now,
        }

        self.courses: Dict[str, Dict[str, Any]] = {}
        self.faqs: Dict[str, Dict[str, Any]] = {}
        # Company knowledge is loaded from the approved knowledge-base files instead
        # of shipping fabricated clinic FAQs as live answers.

        self.knowledge_documents: Dict[str, Dict[str, Any]] = {}
        self.knowledge_chunks: List[Dict[str, Any]] = []
        self.calls: Dict[str, Dict[str, Any]] = {}
        self.call_transcripts: Dict[str, List[Dict[str, Any]]] = {}
        self.enquiries: Dict[str, Dict[str, Any]] = {}
        self.agent_settings: Dict[str, Any] = {
            "id": str(uuid.UUID(int=1)),
            "college_id": DEFAULT_COLLEGE_ID,
            "agent_name": "RMT Assistant",
            "welcome_message": (
                "Thank you for calling Rainbow Media Tech. We help businesses grow through digital marketing, branding, video production, website development and AI-powered automation. "
                "I'm the AI assistant at Rainbow Media Tech. How may I help you today?"
            ),
            "default_language": "en-IN",
            "supported_languages": ["en-IN", "hi-IN", "mr-IN"],
            "tts_voice": settings.sarvam_tts_voice,
            "tts_model": settings.sarvam_tts_model,
            "stt_model": settings.sarvam_stt_model,
            "llm_model": settings.active_llm_model,
            "max_call_duration_seconds": settings.max_call_duration_seconds,
            "silence_timeout_seconds": settings.silence_timeout_seconds,
            "human_transfer_number": settings.college_human_transfer_number or None,
            "office_hours": "Not specified; confirm with the RMT team",
            "is_agent_available": True,
            "enable_call_recording": settings.enable_call_recording,
            "enable_transcript_storage": settings.enable_transcript_storage,
            "transcript_retention_days": 30,
        }
        self.admin_users: Dict[str, Dict[str, Any]] = {}
        self.audit_logs: List[Dict[str, Any]] = []

    async def get_active_college(self) -> Dict[str, Any]:
        return dict(self.colleges[DEFAULT_COLLEGE_ID])

    async def update_college(self, college_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        target = self.colleges.get(college_id) or self.colleges[DEFAULT_COLLEGE_ID]
        target.update({k: v for k, v in updates.items() if v is not None})
        target["updated_at"] = datetime.now(timezone.utc).isoformat()
        return dict(target)

    async def get_agent_settings(self) -> Dict[str, Any]:
        return dict(self.agent_settings)

    async def update_agent_settings(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        self.agent_settings.update({k: v for k, v in updates.items() if v is not None})
        self.agent_settings["updated_at"] = datetime.now(timezone.utc).isoformat()
        return dict(self.agent_settings)

    async def list_doctors(self, active_only: bool = True) -> List[Dict[str, Any]]:
        rows = list(self.doctors.values())
        if active_only:
            rows = [r for r in rows if r.get("is_active", True)]
        return sorted(rows, key=lambda d: d.get("name", ""))

    async def get_doctor(self, doctor_id: str) -> Optional[Dict[str, Any]]:
        d = self.doctors.get(doctor_id)
        return dict(d) if d else None

    async def find_doctors(self, query: str = "") -> List[Dict[str, Any]]:
        docs = await self.list_doctors(active_only=True)
        q = (query or "").strip().lower()
        if not q:
            return docs
        matched = [
            d for d in docs
            if q in d.get("name", "").lower()
            or q in d.get("specialization", "").lower()
            or q in (d.get("notes") or "").lower()
        ]
        return matched or docs

    async def create_doctor(self, data: Dict[str, Any]) -> Dict[str, Any]:
        did = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        row = {
            "id": did,
            "clinic_id": data.get("clinic_id") or DEFAULT_COLLEGE_ID,
            "is_active": True,
            "created_at": now,
            "updated_at": now,
            **data,
        }
        self.doctors[did] = row
        return dict(row)

    async def update_doctor(self, doctor_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if doctor_id not in self.doctors:
            return None
        self.doctors[doctor_id].update({k: v for k, v in updates.items() if v is not None})
        self.doctors[doctor_id]["updated_at"] = datetime.now(timezone.utc).isoformat()
        return dict(self.doctors[doctor_id])

    async def delete_doctor(self, doctor_id: str) -> bool:
        return self.doctors.pop(doctor_id, None) is not None

    async def get_doctor_open_slots(self, doctor_id: str, appointment_date: str) -> Dict[str, Any]:
        doc = await self.get_doctor(doctor_id)
        if not doc:
            return {"found": False, "open_slots": [], "reason": "Doctor not found"}

        try:
            target_dt = date.fromisoformat(appointment_date)
        except ValueError:
            target_dt = date.today()
            appointment_date = target_dt.isoformat()

        weekday = target_dt.strftime("%a")
        available_days = doc.get("available_days") or []
        if available_days and weekday not in available_days:
            return {
                "found": True,
                "doctor": doc,
                "date": appointment_date,
                "is_available_on_date": False,
                "open_slots": [],
                "reason": f"{doc['name']} does not hold OPD on {weekday}. Available days: {', '.join(available_days)}.",
            }

        is_today = target_dt == date.today()
        if is_today and (not doc.get("is_present_today", True) or doc.get("availability_status") in ("on_leave", "offline")):
            return {
                "found": True,
                "doctor": doc,
                "date": appointment_date,
                "is_available_on_date": False,
                "open_slots": [],
                "reason": f"{doc['name']} is currently marked {doc.get('availability_status', 'unavailable')} today.",
            }

        all_slots = _generate_slots(doc.get("slot_start"), doc.get("slot_end"), doc.get("slot_duration_minutes", 15))
        all_slots += _generate_slots(
            doc.get("evening_slot_start"), doc.get("evening_slot_end"), doc.get("slot_duration_minutes", 15)
        )
        taken = {
            a["appointment_time"]
            for a in self.appointments.values()
            if a.get("doctor_id") == doctor_id
            and a.get("appointment_date") == appointment_date
            and a.get("status") in ("booked", "checked_in")
        }
        open_slots = [s for s in all_slots if s not in taken]
        return {
            "found": True,
            "doctor": doc,
            "date": appointment_date,
            "is_available_on_date": bool(open_slots),
            "open_slots": open_slots,
            "booked_slots": sorted(taken),
        }

    async def upsert_patient(self, data: Dict[str, Any]) -> Dict[str, Any]:
        phone = data["phone_number"]
        now = datetime.now(timezone.utc).isoformat()
        for existing in self.patients.values():
            if existing.get("phone_number") == phone:
                existing.update({k: v for k, v in data.items() if v is not None})
                existing["phone_masked"] = mask_phone_number(phone)
                existing["updated_at"] = now
                return dict(existing)

        pid = str(uuid.uuid4())
        row = {
            "id": pid,
            "clinic_id": data.get("clinic_id") or DEFAULT_COLLEGE_ID,
            "full_name": data["full_name"],
            "phone_number": phone,
            "phone_masked": mask_phone_number(phone),
            "age": data.get("age"),
            "gender": data.get("gender"),
            "preferred_language": data.get("preferred_language", "en-IN"),
            "medical_notes": mask_sensitive_text(data.get("medical_notes") or ""),
            "consent_given": bool(data.get("consent_given", True)),
            "created_at": now,
            "updated_at": now,
        }
        self.patients[pid] = row
        return dict(row)

    async def list_patients(self, limit: int = 100) -> List[Dict[str, Any]]:
        rows = list(self.patients.values())
        rows.sort(key=lambda r: r.get("updated_at", ""), reverse=True)
        return rows[:limit]

    async def create_appointment(self, data: Dict[str, Any]) -> Dict[str, Any]:
        doctor_id = data["doctor_id"]
        apt_date = data["appointment_date"]
        apt_time = data["appointment_time"]

        # Prevent double booking same doctor + date + time
        for existing in self.appointments.values():
            if (
                existing.get("doctor_id") == doctor_id
                and existing.get("appointment_date") == apt_date
                and existing.get("appointment_time") == apt_time
                and existing.get("status") in ("booked", "checked_in")
            ):
                raise ValueError(f"Slot {apt_time} on {apt_date} is already booked for this doctor.")

        doc = await self.get_doctor(doctor_id)
        aid = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        code = f"APT-{random.randint(1100, 9999)}"
        while any(a.get("booking_code") == code for a in self.appointments.values()):
            code = f"APT-{random.randint(1100, 9999)}"

        row = {
            "id": aid,
            "booking_code": code,
            "clinic_id": data.get("clinic_id") or DEFAULT_COLLEGE_ID,
            "doctor_id": doctor_id,
            "doctor_name": doc.get("name") if doc else data.get("doctor_name", "Doctor"),
            "patient_id": data["patient_id"],
            "patient_name": data.get("patient_name", ""),
            "patient_phone_masked": data.get("patient_phone_masked", ""),
            "call_uuid": data.get("call_uuid"),
            "appointment_date": apt_date,
            "appointment_time": apt_time,
            "visit_reason": mask_sensitive_text(data.get("visit_reason", "")),
            "status": "booked",
            "preferred_language": data.get("preferred_language", "en-IN"),
            "doctor_notified": bool(data.get("doctor_notified", False)),
            "created_at": now,
            "updated_at": now,
        }
        self.appointments[aid] = row
        return dict(row)

    async def list_appointments(
        self, date_filter: Optional[str] = None, doctor_id: Optional[str] = None, limit: int = 100
    ) -> List[Dict[str, Any]]:
        rows = list(self.appointments.values())
        if date_filter:
            rows = [r for r in rows if r.get("appointment_date") == date_filter]
        if doctor_id:
            rows = [r for r in rows if r.get("doctor_id") == doctor_id]
        rows.sort(key=lambda r: (r.get("appointment_date", ""), r.get("appointment_time", "")))
        return rows[:limit]

    async def find_appointments(self, phone_or_code: str) -> List[Dict[str, Any]]:
        key = (phone_or_code or "").strip().lower()
        if not key:
            return []
        matched_patient_ids = {
            p["id"] for p in self.patients.values() if key in p.get("phone_number", "").lower()
        }
        res = []
        for apt in self.appointments.values():
            if key == apt.get("booking_code", "").lower() or apt.get("patient_id") in matched_patient_ids:
                res.append(dict(apt))
        res.sort(key=lambda a: (a.get("appointment_date", ""), a.get("appointment_time", "")), reverse=True)
        return res

    async def update_appointment(self, appointment_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if appointment_id not in self.appointments:
            return None
        self.appointments[appointment_id].update({k: v for k, v in updates.items() if v is not None})
        self.appointments[appointment_id]["updated_at"] = datetime.now(timezone.utc).isoformat()
        return dict(self.appointments[appointment_id])

    async def create_doctor_notification(self, data: Dict[str, Any]) -> Dict[str, Any]:
        nid = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        doc = await self.get_doctor(data["doctor_id"])
        row = {
            "id": nid,
            "clinic_id": data.get("clinic_id") or DEFAULT_COLLEGE_ID,
            "doctor_id": data["doctor_id"],
            "doctor_name": doc.get("name") if doc else data.get("doctor_name", "Doctor"),
            "appointment_id": data.get("appointment_id"),
            "channel": data.get("channel", "dashboard"),
            "delivery_status": data.get("delivery_status", "sent"),
            "title": data["title"],
            "message": mask_sensitive_text(data["message"]),
            "is_read": False,
            "created_at": now,
        }
        self.doctor_notifications[nid] = row
        return dict(row)

    async def list_doctor_notifications(self, limit: int = 100) -> List[Dict[str, Any]]:
        rows = list(self.doctor_notifications.values())
        rows.sort(key=lambda r: r.get("created_at", ""), reverse=True)
        return rows[:limit]

    async def mark_notification_read(self, notification_id: str) -> Optional[Dict[str, Any]]:
        if notification_id not in self.doctor_notifications:
            return None
        self.doctor_notifications[notification_id]["is_read"] = True
        return dict(self.doctor_notifications[notification_id])

    async def list_courses(self, active_only: bool = True) -> List[Dict[str, Any]]:
        rows = list(self.courses.values())
        return [r for r in rows if r.get("is_active", True)] if active_only else rows

    async def create_course(self, data: Dict[str, Any]) -> Dict[str, Any]:
        cid = str(uuid.uuid4())
        row = {"id": cid, "college_id": data.get("college_id") or DEFAULT_COLLEGE_ID, "is_active": True, **data}
        self.courses[cid] = row
        return dict(row)

    async def update_course(self, course_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if course_id not in self.courses:
            return None
        self.courses[course_id].update({k: v for k, v in updates.items() if v is not None})
        return dict(self.courses[course_id])

    async def delete_course(self, course_id: str) -> bool:
        return self.courses.pop(course_id, None) is not None

    async def list_faqs(self, active_only: bool = True) -> List[Dict[str, Any]]:
        rows = list(self.faqs.values())
        if active_only:
            rows = [r for r in rows if r.get("is_active", True) and r.get("is_approved", True)]
        return rows

    async def create_faq(self, data: Dict[str, Any]) -> Dict[str, Any]:
        fid = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        row = {
            "id": fid,
            "college_id": data.get("college_id") or DEFAULT_COLLEGE_ID,
            "is_approved": data.get("is_approved", True),
            "is_active": data.get("is_active", True),
            "ask_count": 0,
            "created_at": now,
            "updated_at": now,
            **data,
        }
        self.faqs[fid] = row
        return dict(row)

    async def update_faq(self, faq_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if faq_id not in self.faqs:
            return None
        self.faqs[faq_id].update({k: v for k, v in updates.items() if v is not None})
        self.faqs[faq_id]["updated_at"] = datetime.now(timezone.utc).isoformat()
        return dict(self.faqs[faq_id])

    async def delete_faq(self, faq_id: str) -> bool:
        return self.faqs.pop(faq_id, None) is not None

    async def increment_faq_ask_count(self, faq_id: str) -> None:
        if faq_id in self.faqs:
            self.faqs[faq_id]["ask_count"] = int(self.faqs[faq_id].get("ask_count", 0)) + 1

    async def list_knowledge_documents(self) -> List[Dict[str, Any]]:
        return sorted(list(self.knowledge_documents.values()), key=lambda x: x.get("created_at", ""), reverse=True)

    async def get_knowledge_document(self, doc_id: str) -> Optional[Dict[str, Any]]:
        doc = self.knowledge_documents.get(doc_id)
        return dict(doc) if doc else None

    async def create_knowledge_document(self, data: Dict[str, Any]) -> Dict[str, Any]:
        doc_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        row = {
            "id": doc_id,
            "college_id": data.get("college_id") or DEFAULT_COLLEGE_ID,
            "chunk_count": 0,
            "status": "pending",
            "is_approved": data.get("is_approved", True),
            "is_active": data.get("is_active", True),
            "metadata": data.get("metadata", {}),
            "created_at": now,
            "updated_at": now,
            **data,
        }
        self.knowledge_documents[doc_id] = row
        return dict(row)

    async def update_knowledge_document(self, doc_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        if doc_id not in self.knowledge_documents:
            return None
        self.knowledge_documents[doc_id].update({k: v for k, v in updates.items() if v is not None})
        self.knowledge_documents[doc_id]["updated_at"] = datetime.now(timezone.utc).isoformat()
        if "is_approved" in updates or "is_active" in updates:
            for chunk in self.knowledge_chunks:
                if chunk["document_id"] == doc_id:
                    if "is_approved" in updates:
                        chunk["is_approved"] = updates["is_approved"]
                    if "is_active" in updates:
                        chunk["is_active"] = updates["is_active"]
        return dict(self.knowledge_documents[doc_id])

    async def replace_document_chunks(
        self, document_id: str, college_id: str, chunks: List[Dict[str, Any]]
    ) -> int:
        self.knowledge_chunks = [c for c in self.knowledge_chunks if c["document_id"] != document_id]
        doc = self.knowledge_documents.get(document_id, {})
        is_approved = doc.get("is_approved", True)
        is_active = doc.get("is_active", True)
        for ch in chunks:
            self.knowledge_chunks.append(
                {
                    "id": str(uuid.uuid4()),
                    "document_id": document_id,
                    "college_id": college_id,
                    "is_approved": is_approved,
                    "is_active": is_active,
                    **ch,
                }
            )
        return len(chunks)

    async def search_knowledge_chunks(
        self,
        query_embedding: List[float],
        match_count: int = 5,
        min_similarity: float = 0.25,
        college_id: Optional[str] = None,
        language: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        scored = []
        for ch in self.knowledge_chunks:
            if not ch.get("is_approved", True) or not ch.get("is_active", True):
                continue
            if college_id and ch.get("college_id") != college_id:
                continue
            sim = _cosine_similarity(query_embedding, ch.get("embedding", []))
            if sim >= min_similarity:
                scored.append(
                    {
                        "id": ch["id"],
                        "document_id": ch["document_id"],
                        "college_id": ch["college_id"],
                        "content": ch["content"],
                        "category": ch.get("category", "General"),
                        "language": ch.get("language", "en-IN"),
                        "metadata": ch.get("metadata", {}),
                        "similarity": sim,
                    }
                )
        scored.sort(key=lambda item: item["similarity"], reverse=True)
        return scored[:match_count]

    async def upsert_call(self, call_data: Dict[str, Any]) -> Dict[str, Any]:
        call_uuid = call_data["call_uuid"]
        now = datetime.now(timezone.utc).isoformat()
        existing = self.calls.get(call_uuid)
        if existing:
            existing.update({k: v for k, v in call_data.items() if v is not None})
            existing["updated_at"] = now
            return dict(existing)

        record = {
            "id": str(uuid.uuid4()),
            "college_id": DEFAULT_COLLEGE_ID,
            "direction": "inbound",
            "status": "initiated",
            "detected_language": "en-IN",
            "languages_used": ["en-IN"],
            "started_at": now,
            "duration_seconds": 0,
            "consent_transcript_storage": False,
            "consent_recording": False,
            "is_simulated": False,
            "metadata": {},
            "created_at": now,
            "updated_at": now,
            **call_data,
        }
        self.calls[call_uuid] = record
        return dict(record)

    async def get_call_by_uuid(self, call_uuid: str) -> Optional[Dict[str, Any]]:
        row = self.calls.get(call_uuid)
        return dict(row) if row else None

    async def list_calls(self, limit: int = 50, status: Optional[str] = None) -> List[Dict[str, Any]]:
        rows = list(self.calls.values())
        if status:
            rows = [r for r in rows if r.get("status") == status]
        rows.sort(key=lambda r: r.get("started_at", ""), reverse=True)
        return rows[:limit]

    async def append_transcript_turn(
        self,
        call_id: str,
        call_uuid: str,
        turn_index: int,
        speaker: str,
        language: str,
        content: str,
        latency_ms: Optional[int] = None,
        retention_days: int = 30,
    ) -> Optional[Dict[str, Any]]:
        row = {
            "id": str(uuid.uuid4()),
            "call_id": call_id,
            "call_uuid": call_uuid,
            "turn_index": turn_index,
            "speaker": speaker,
            "language": language,
            "content": mask_sensitive_text(content),
            "latency_ms": latency_ms,
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=retention_days)).isoformat(),
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        self.call_transcripts.setdefault(call_uuid, []).append(row)
        return dict(row)

    async def get_call_transcripts(self, call_uuid: str) -> List[Dict[str, Any]]:
        call = self.calls.get(call_uuid)
        if not call or not call.get("consent_transcript_storage", False):
            return []
        return list(self.call_transcripts.get(call_uuid, []))

    async def create_enquiry(self, data: Dict[str, Any]) -> Dict[str, Any]:
        eid = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        contact = data.get("contact_number", "")
        row = {
            "id": eid,
            "college_id": data.get("college_id") or DEFAULT_COLLEGE_ID,
            "call_id": data.get("call_id"),
            "call_uuid": data.get("call_uuid"),
            "caller_name": data["caller_name"],
            "contact_number_masked": mask_phone_number(contact),
            "contact_number_encrypted_or_last4": contact[-4:] if len(contact) >= 4 else contact,
            "contact_number": contact,
            "interested_course": data.get("interested_course"),
            "enquiry_notes": mask_sensitive_text(data.get("enquiry_notes", "")),
            "preferred_callback_time": data.get("preferred_callback_time"),
            "preferred_language": data.get("preferred_language", "en-IN"),
            "consent_given": bool(data.get("consent_given", False)),
            "status": "new",
            "created_at": now,
            "updated_at": now,
        }
        self.enquiries[eid] = row
        return dict(row)

    async def list_enquiries(self, limit: int = 50) -> List[Dict[str, Any]]:
        rows = list(self.enquiries.values())
        rows.sort(key=lambda r: r.get("created_at", ""), reverse=True)
        return rows[:limit]

    async def update_enquiry_status(self, enquiry_id: str, status: str) -> Optional[Dict[str, Any]]:
        if enquiry_id not in self.enquiries:
            return None
        self.enquiries[enquiry_id]["status"] = status
        self.enquiries[enquiry_id]["updated_at"] = datetime.now(timezone.utc).isoformat()
        return dict(self.enquiries[enquiry_id])

    async def get_admin_by_auth_user_id(self, auth_user_id: str) -> Optional[Dict[str, Any]]:
        return self.admin_users.get(auth_user_id)

    async def log_audit(
        self,
        action: str,
        resource_type: str,
        resource_id: Optional[str] = None,
        actor_email: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
    ) -> None:
        self.audit_logs.append(
            {
                "id": str(uuid.uuid4()),
                "actor_email": actor_email,
                "action": action,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "details": details or {},
                "ip_address": ip_address,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
        )

    async def get_overview_metrics(self) -> Dict[str, Any]:
        calls = list(self.calls.values())
        total = len(calls)
        active = sum(1 for c in calls if c.get("status") in ("initiated", "in_progress"))
        completed = sum(1 for c in calls if c.get("status") in ("completed", "transferred"))
        failed = sum(1 for c in calls if c.get("status") in ("failed", "missed"))
        durations = [int(c.get("duration_seconds") or 0) for c in calls if c.get("duration_seconds")]
        latencies = [int(c.get("avg_response_latency_ms")) for c in calls if c.get("avg_response_latency_ms")]
        lang_counts: Dict[str, int] = {}
        for c in calls:
            lang = c.get("detected_language", "en-IN")
            lang_counts[lang] = lang_counts.get(lang, 0) + 1
        top_faqs = sorted(self.faqs.values(), key=lambda f: f.get("ask_count", 0), reverse=True)[:5]

        today_str = date.today().isoformat()
        doctors_present = sum(
            1
            for d in self.doctors.values()
            if d.get("is_active", True) and d.get("is_present_today", True)
        )
        appointments_today = sum(
            1
            for a in self.appointments.values()
            if a.get("appointment_date") == today_str and a.get("status") in ("booked", "checked_in", "completed")
        )
        unread_notifications = sum(
            1 for n in self.doctor_notifications.values() if not n.get("is_read", False)
        )

        return {
            "total_calls": total,
            "active_calls": active,
            "completed_calls": completed,
            "missed_or_failed_calls": failed,
            "avg_call_duration_seconds": round(sum(durations) / len(durations), 1) if durations else 0.0,
            "avg_response_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else 0.0,
            "language_distribution": lang_counts,
            "top_faqs": [{"question": f["question"], "ask_count": f.get("ask_count", 0)} for f in top_faqs],
            "enquiries_count": len(self.enquiries),
            "doctors_total": len(self.doctors),
            "doctors_present": doctors_present,
            "appointments_today": appointments_today,
            "appointments_total": len(self.appointments),
            "patients_count": len(self.patients),
            "unread_doctor_notifications": unread_notifications,
        }

    async def purge_expired_transcripts(self) -> int:
        now = datetime.now(timezone.utc)
        removed = 0
        for call_uuid, turns in list(self.call_transcripts.items()):
            kept = []
            for t in turns:
                exp_str = t.get("expires_at")
                if exp_str and datetime.fromisoformat(exp_str) <= now:
                    removed += 1
                else:
                    kept.append(t)
            self.call_transcripts[call_uuid] = kept
        return removed


class SupabaseRepository(DatabaseRepository):
    """Production repository backed by Supabase PostgreSQL + pgvector using service_role credentials."""

    is_mock: bool = False

    def __init__(self, settings: Settings):
        from supabase import create_client

        self.settings = settings
        self.client = create_client(settings.supabase_url, settings.supabase_service_role_key)

    async def _run(self, fn):
        return await asyncio.to_thread(fn)

    async def get_active_college(self) -> Dict[str, Any]:
        res = await self._run(
            lambda: self.client.table("clinics").select("*").eq("is_active", True).limit(1).execute()
        )
        if res.data:
            return res.data[0]
        return {"id": DEFAULT_COLLEGE_ID, "name": self.settings.active_clinic_name, "description": ""}

    async def update_college(self, college_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        payload = {k: v for k, v in updates.items() if v is not None}
        res = await self._run(
            lambda: self.client.table("clinics").update(payload).eq("id", college_id).execute()
        )
        return res.data[0] if res.data else {}

    async def get_agent_settings(self) -> Dict[str, Any]:
        res = await self._run(lambda: self.client.table("agent_settings").select("*").limit(1).execute())
        if res.data:
            return res.data[0]
        return {
            "college_id": DEFAULT_COLLEGE_ID,
            "agent_name": "RMT Assistant",
            "welcome_message": (
                "Thank you for calling Rainbow Media Tech. We help businesses grow through marketing, creative production, websites, AI, and automation. "
                "How may I help you today?"
            ),
            "default_language": "en-IN",
            "supported_languages": ["en-IN", "hi-IN", "mr-IN"],
            "tts_voice": self.settings.sarvam_tts_voice,
            "tts_model": self.settings.sarvam_tts_model,
            "stt_model": self.settings.sarvam_stt_model,
            "llm_model": self.settings.active_llm_model,
            "max_call_duration_seconds": self.settings.max_call_duration_seconds,
            "silence_timeout_seconds": self.settings.silence_timeout_seconds,
            "human_transfer_number": self.settings.college_human_transfer_number or None,
            "office_hours": "Mon-Sat 9:30 AM - 8:30 PM IST",
            "is_agent_available": True,
            "enable_call_recording": self.settings.enable_call_recording,
            "enable_transcript_storage": self.settings.enable_transcript_storage,
            "transcript_retention_days": 30,
        }

    async def update_agent_settings(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        current = await self.get_agent_settings()
        payload = {k: v for k, v in updates.items() if v is not None}
        if current.get("id"):
            res = await self._run(
                lambda: self.client.table("agent_settings").update(payload).eq("id", current["id"]).execute()
            )
        else:
            res = await self._run(lambda: self.client.table("agent_settings").insert(payload).execute())
        return res.data[0] if res.data else current

    async def list_doctors(self, active_only: bool = True) -> List[Dict[str, Any]]:
        def _q():
            q = self.client.table("doctors").select("*")
            if active_only:
                q = q.eq("is_active", True)
            return q.order("name").execute()

        res = await self._run(_q)
        return res.data or []

    async def get_doctor(self, doctor_id: str) -> Optional[Dict[str, Any]]:
        res = await self._run(lambda: self.client.table("doctors").select("*").eq("id", doctor_id).limit(1).execute())
        return res.data[0] if res.data else None

    async def find_doctors(self, query: str = "") -> List[Dict[str, Any]]:
        docs = await self.list_doctors(active_only=True)
        q = (query or "").strip().lower()
        if not q:
            return docs
        matched = [
            d for d in docs
            if q in d.get("name", "").lower()
            or q in d.get("specialization", "").lower()
            or q in (d.get("notes") or "").lower()
        ]
        return matched or docs

    async def create_doctor(self, data: Dict[str, Any]) -> Dict[str, Any]:
        res = await self._run(lambda: self.client.table("doctors").insert(data).execute())
        return res.data[0]

    async def update_doctor(self, doctor_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        payload = {k: v for k, v in updates.items() if v is not None}
        res = await self._run(lambda: self.client.table("doctors").update(payload).eq("id", doctor_id).execute())
        return res.data[0] if res.data else None

    async def delete_doctor(self, doctor_id: str) -> bool:
        res = await self._run(lambda: self.client.table("doctors").delete().eq("id", doctor_id).execute())
        return bool(res.data)

    async def get_doctor_open_slots(self, doctor_id: str, appointment_date: str) -> Dict[str, Any]:
        doc = await self.get_doctor(doctor_id)
        if not doc:
            return {"found": False, "open_slots": [], "reason": "Doctor not found"}
        try:
            target_dt = date.fromisoformat(appointment_date)
        except ValueError:
            target_dt = date.today()
            appointment_date = target_dt.isoformat()

        weekday = target_dt.strftime("%a")
        available_days = doc.get("available_days") or []
        if available_days and weekday not in available_days:
            return {
                "found": True,
                "doctor": doc,
                "date": appointment_date,
                "is_available_on_date": False,
                "open_slots": [],
                "reason": f"{doc['name']} does not hold OPD on {weekday}.",
            }
        if target_dt == date.today() and (
            not doc.get("is_present_today", True) or doc.get("availability_status") in ("on_leave", "offline")
        ):
            return {
                "found": True,
                "doctor": doc,
                "date": appointment_date,
                "is_available_on_date": False,
                "open_slots": [],
                "reason": f"{doc['name']} is marked {doc.get('availability_status', 'unavailable')} today.",
            }

        all_slots = _generate_slots(doc.get("slot_start"), doc.get("slot_end"), doc.get("slot_duration_minutes", 15))
        all_slots += _generate_slots(
            doc.get("evening_slot_start"), doc.get("evening_slot_end"), doc.get("slot_duration_minutes", 15)
        )
        apts = await self.list_appointments(date_filter=appointment_date, doctor_id=doctor_id)
        taken = {a["appointment_time"] for a in apts if a.get("status") in ("booked", "checked_in")}
        open_slots = [s for s in all_slots if s not in taken]
        return {
            "found": True,
            "doctor": doc,
            "date": appointment_date,
            "is_available_on_date": bool(open_slots),
            "open_slots": open_slots,
            "booked_slots": sorted(taken),
        }

    async def upsert_patient(self, data: Dict[str, Any]) -> Dict[str, Any]:
        phone = data["phone_number"]
        existing = await self._run(
            lambda: self.client.table("patients").select("*").eq("phone_number", phone).limit(1).execute()
        )
        payload = {
            "clinic_id": data.get("clinic_id") or DEFAULT_COLLEGE_ID,
            "full_name": data["full_name"],
            "phone_number": phone,
            "phone_masked": mask_phone_number(phone),
            "age": data.get("age"),
            "gender": data.get("gender"),
            "preferred_language": data.get("preferred_language", "en-IN"),
            "medical_notes": mask_sensitive_text(data.get("medical_notes") or ""),
            "consent_given": bool(data.get("consent_given", True)),
        }
        if existing.data:
            pid = existing.data[0]["id"]
            res = await self._run(lambda: self.client.table("patients").update(payload).eq("id", pid).execute())
        else:
            res = await self._run(lambda: self.client.table("patients").insert(payload).execute())
        return res.data[0]

    async def list_patients(self, limit: int = 100) -> List[Dict[str, Any]]:
        res = await self._run(
            lambda: self.client.table("patients").select("*").order("updated_at", desc=True).limit(limit).execute()
        )
        return res.data or []

    async def create_appointment(self, data: Dict[str, Any]) -> Dict[str, Any]:
        existing = await self.list_appointments(date_filter=data["appointment_date"], doctor_id=data["doctor_id"])
        for a in existing:
            if a.get("appointment_time") == data["appointment_time"] and a.get("status") in ("booked", "checked_in"):
                raise ValueError(
                    f"Slot {data['appointment_time']} on {data['appointment_date']} is already booked."
                )
        code = f"APT-{random.randint(1100, 9999)}"
        row = {
            "booking_code": code,
            "clinic_id": data.get("clinic_id") or DEFAULT_COLLEGE_ID,
            "doctor_id": data["doctor_id"],
            "patient_id": data["patient_id"],
            "call_uuid": data.get("call_uuid"),
            "appointment_date": data["appointment_date"],
            "appointment_time": data["appointment_time"],
            "visit_reason": mask_sensitive_text(data.get("visit_reason", "")),
            "status": "booked",
            "preferred_language": data.get("preferred_language", "en-IN"),
            "doctor_notified": bool(data.get("doctor_notified", False)),
        }
        res = await self._run(lambda: self.client.table("appointments").insert(row).execute())
        return res.data[0]

    async def list_appointments(
        self, date_filter: Optional[str] = None, doctor_id: Optional[str] = None, limit: int = 100
    ) -> List[Dict[str, Any]]:
        def _q():
            q = self.client.table("appointments").select("*, doctors(name,specialization), patients(full_name,phone_masked)")
            if date_filter:
                q = q.eq("appointment_date", date_filter)
            if doctor_id:
                q = q.eq("doctor_id", doctor_id)
            return q.order("appointment_date").order("appointment_time").limit(limit).execute()

        res = await self._run(_q)
        rows = []
        for r in res.data or []:
            doc = r.pop("doctors", None) or {}
            pat = r.pop("patients", None) or {}
            r["doctor_name"] = doc.get("name")
            r["patient_name"] = pat.get("full_name")
            r["patient_phone_masked"] = pat.get("phone_masked")
            rows.append(r)
        return rows

    async def find_appointments(self, phone_or_code: str) -> List[Dict[str, Any]]:
        key = (phone_or_code or "").strip()
        if not key:
            return []
        by_code = await self._run(
            lambda: self.client.table("appointments").select("*").ilike("booking_code", key).execute()
        )
        if by_code.data:
            return by_code.data
        pat = await self._run(
            lambda: self.client.table("patients").select("id").ilike("phone_number", f"%{key}%").execute()
        )
        pids = [p["id"] for p in (pat.data or [])]
        if not pids:
            return []
        res = await self._run(
            lambda: self.client.table("appointments").select("*").in_("patient_id", pids).order("appointment_date", desc=True).execute()
        )
        return res.data or []

    async def update_appointment(self, appointment_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        payload = {k: v for k, v in updates.items() if v is not None}
        res = await self._run(
            lambda: self.client.table("appointments").update(payload).eq("id", appointment_id).execute()
        )
        return res.data[0] if res.data else None

    async def create_doctor_notification(self, data: Dict[str, Any]) -> Dict[str, Any]:
        row = {
            "clinic_id": data.get("clinic_id") or DEFAULT_COLLEGE_ID,
            "doctor_id": data["doctor_id"],
            "appointment_id": data.get("appointment_id"),
            "channel": data.get("channel", "dashboard"),
            "delivery_status": data.get("delivery_status", "sent"),
            "title": data["title"],
            "message": mask_sensitive_text(data["message"]),
            "is_read": False,
        }
        res = await self._run(lambda: self.client.table("doctor_notifications").insert(row).execute())
        return res.data[0]

    async def list_doctor_notifications(self, limit: int = 100) -> List[Dict[str, Any]]:
        res = await self._run(
            lambda: self.client.table("doctor_notifications")
            .select("*, doctors(name)")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        rows = []
        for r in res.data or []:
            doc = r.pop("doctors", None) or {}
            r["doctor_name"] = doc.get("name")
            rows.append(r)
        return rows

    async def mark_notification_read(self, notification_id: str) -> Optional[Dict[str, Any]]:
        res = await self._run(
            lambda: self.client.table("doctor_notifications").update({"is_read": True}).eq("id", notification_id).execute()
        )
        return res.data[0] if res.data else None

    async def list_courses(self, active_only: bool = True) -> List[Dict[str, Any]]:
        return []

    async def create_course(self, data: Dict[str, Any]) -> Dict[str, Any]:
        return data

    async def update_course(self, course_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        return None

    async def delete_course(self, course_id: str) -> bool:
        return False

    async def list_faqs(self, active_only: bool = True) -> List[Dict[str, Any]]:
        def _q():
            q = self.client.table("faqs").select("*")
            if active_only:
                q = q.eq("is_active", True).eq("is_approved", True)
            return q.order("created_at", desc=True).execute()

        res = await self._run(_q)
        return res.data or []

    async def create_faq(self, data: Dict[str, Any]) -> Dict[str, Any]:
        res = await self._run(lambda: self.client.table("faqs").insert(data).execute())
        return res.data[0]

    async def update_faq(self, faq_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        payload = {k: v for k, v in updates.items() if v is not None}
        res = await self._run(lambda: self.client.table("faqs").update(payload).eq("id", faq_id).execute())
        return res.data[0] if res.data else None

    async def delete_faq(self, faq_id: str) -> bool:
        res = await self._run(lambda: self.client.table("faqs").delete().eq("id", faq_id).execute())
        return bool(res.data)

    async def increment_faq_ask_count(self, faq_id: str) -> None:
        res = await self._run(lambda: self.client.table("faqs").select("ask_count").eq("id", faq_id).limit(1).execute())
        if res.data:
            new_count = int(res.data[0].get("ask_count") or 0) + 1
            await self._run(lambda: self.client.table("faqs").update({"ask_count": new_count}).eq("id", faq_id).execute())

    async def list_knowledge_documents(self) -> List[Dict[str, Any]]:
        res = await self._run(
            lambda: self.client.table("knowledge_documents")
            .select("id,college_id,title,source_type,source_uri,category,language,chunk_count,status,error_message,is_approved,is_active,metadata,indexed_at,created_at,updated_at")
            .order("created_at", desc=True)
            .execute()
        )
        return res.data or []

    async def get_knowledge_document(self, doc_id: str) -> Optional[Dict[str, Any]]:
        res = await self._run(lambda: self.client.table("knowledge_documents").select("*").eq("id", doc_id).limit(1).execute())
        return res.data[0] if res.data else None

    async def create_knowledge_document(self, data: Dict[str, Any]) -> Dict[str, Any]:
        res = await self._run(lambda: self.client.table("knowledge_documents").insert(data).execute())
        return res.data[0]

    async def update_knowledge_document(self, doc_id: str, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        payload = {k: v for k, v in updates.items() if v is not None}
        res = await self._run(lambda: self.client.table("knowledge_documents").update(payload).eq("id", doc_id).execute())
        if "is_approved" in payload or "is_active" in payload:
            chunk_patch = {k: payload[k] for k in ("is_approved", "is_active") if k in payload}
            if chunk_patch:
                await self._run(
                    lambda: self.client.table("knowledge_chunks").update(chunk_patch).eq("document_id", doc_id).execute()
                )
        return res.data[0] if res.data else None

    async def replace_document_chunks(
        self, document_id: str, college_id: str, chunks: List[Dict[str, Any]]
    ) -> int:
        await self._run(lambda: self.client.table("knowledge_chunks").delete().eq("document_id", document_id).execute())
        doc = await self.get_knowledge_document(document_id)
        is_approved = doc.get("is_approved", True) if doc else True
        is_active = doc.get("is_active", True) if doc else True
        rows = [
            {
                "document_id": document_id,
                "college_id": college_id,
                "chunk_index": ch["chunk_index"],
                "content": ch["content"],
                "token_estimate": ch.get("token_estimate", 0),
                "category": ch.get("category", "General"),
                "language": ch.get("language", "en-IN"),
                "metadata": ch.get("metadata", {}),
                "embedding": ch["embedding"],
                "is_approved": is_approved,
                "is_active": is_active,
            }
            for ch in chunks
        ]
        if rows:
            await self._run(lambda: self.client.table("knowledge_chunks").insert(rows).execute())
        return len(rows)

    async def search_knowledge_chunks(
        self,
        query_embedding: List[float],
        match_count: int = 5,
        min_similarity: float = 0.25,
        college_id: Optional[str] = None,
        language: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        params = {
            "query_embedding": query_embedding,
            "match_count": match_count,
            "min_similarity": min_similarity,
            "filter_college_id": college_id,
            "filter_language": language,
        }
        res = await self._run(lambda: self.client.rpc("match_knowledge_chunks", params).execute())
        return res.data or []

    async def upsert_call(self, call_data: Dict[str, Any]) -> Dict[str, Any]:
        payload = {k: v for k, v in call_data.items() if v is not None}
        res = await self._run(lambda: self.client.table("calls").upsert(payload, on_conflict="call_uuid").execute())
        return res.data[0] if res.data else payload

    async def get_call_by_uuid(self, call_uuid: str) -> Optional[Dict[str, Any]]:
        res = await self._run(lambda: self.client.table("calls").select("*").eq("call_uuid", call_uuid).limit(1).execute())
        return res.data[0] if res.data else None

    async def list_calls(self, limit: int = 50, status: Optional[str] = None) -> List[Dict[str, Any]]:
        def _q():
            q = self.client.table("calls").select("*")
            if status:
                q = q.eq("status", status)
            return q.order("started_at", desc=True).limit(limit).execute()

        res = await self._run(_q)
        return res.data or []

    async def append_transcript_turn(
        self,
        call_id: str,
        call_uuid: str,
        turn_index: int,
        speaker: str,
        language: str,
        content: str,
        latency_ms: Optional[int] = None,
        retention_days: int = 30,
    ) -> Optional[Dict[str, Any]]:
        row = {
            "call_id": call_id,
            "call_uuid": call_uuid,
            "turn_index": turn_index,
            "speaker": speaker,
            "language": language,
            "content": mask_sensitive_text(content),
            "latency_ms": latency_ms,
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=retention_days)).isoformat(),
        }
        res = await self._run(lambda: self.client.table("call_transcripts").insert(row).execute())
        return res.data[0] if res.data else None

    async def get_call_transcripts(self, call_uuid: str) -> List[Dict[str, Any]]:
        call = await self.get_call_by_uuid(call_uuid)
        if not call or not call.get("consent_transcript_storage", False):
            return []
        res = await self._run(
            lambda: self.client.table("call_transcripts")
            .select("*")
            .eq("call_uuid", call_uuid)
            .order("turn_index")
            .execute()
        )
        return res.data or []

    async def create_enquiry(self, data: Dict[str, Any]) -> Dict[str, Any]:
        contact = data.get("contact_number", "")
        row = {
            "college_id": data.get("college_id") or DEFAULT_COLLEGE_ID,
            "call_id": data.get("call_id"),
            "call_uuid": data.get("call_uuid"),
            "caller_name": data["caller_name"],
            "contact_number_masked": mask_phone_number(contact),
            "contact_number_encrypted_or_last4": contact[-4:] if len(contact) >= 4 else contact,
            "contact_number": contact,
            "interested_course": data.get("interested_course"),
            "enquiry_notes": mask_sensitive_text(data.get("enquiry_notes", "")),
            "preferred_callback_time": data.get("preferred_callback_time"),
            "preferred_language": data.get("preferred_language", "en-IN"),
            "consent_given": bool(data.get("consent_given", False)),
            "status": "new",
        }
        res = await self._run(lambda: self.client.table("enquiries").insert(row).execute())
        return res.data[0]

    async def list_enquiries(self, limit: int = 50) -> List[Dict[str, Any]]:
        res = await self._run(lambda: self.client.table("enquiries").select("*").order("created_at", desc=True).limit(limit).execute())
        return res.data or []

    async def update_enquiry_status(self, enquiry_id: str, status: str) -> Optional[Dict[str, Any]]:
        res = await self._run(lambda: self.client.table("enquiries").update({"status": status}).eq("id", enquiry_id).execute())
        return res.data[0] if res.data else None

    async def get_admin_by_auth_user_id(self, auth_user_id: str) -> Optional[Dict[str, Any]]:
        res = await self._run(
            lambda: self.client.table("admin_users").select("*").eq("auth_user_id", auth_user_id).limit(1).execute()
        )
        return res.data[0] if res.data else None

    async def log_audit(
        self,
        action: str,
        resource_type: str,
        resource_id: Optional[str] = None,
        actor_email: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
    ) -> None:
        row = {
            "actor_email": actor_email,
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "details": details or {},
            "ip_address": ip_address,
        }
        await self._run(lambda: self.client.table("audit_logs").insert(row).execute())

    async def get_overview_metrics(self) -> Dict[str, Any]:
        calls = await self.list_calls(limit=500)
        enquiries = await self.list_enquiries(limit=500)
        faqs = await self.list_faqs(active_only=True)
        doctors = await self.list_doctors(active_only=True)
        today_str = date.today().isoformat()
        apts = await self.list_appointments(date_filter=today_str, limit=500)
        notifs = await self.list_doctor_notifications(limit=200)
        patients = await self.list_patients(limit=500)

        total = len(calls)
        active = sum(1 for c in calls if c.get("status") in ("initiated", "in_progress"))
        completed = sum(1 for c in calls if c.get("status") in ("completed", "transferred"))
        failed = sum(1 for c in calls if c.get("status") in ("failed", "missed"))
        durations = [int(c.get("duration_seconds") or 0) for c in calls if c.get("duration_seconds")]
        latencies = [int(c.get("avg_response_latency_ms")) for c in calls if c.get("avg_response_latency_ms")]
        lang_counts: Dict[str, int] = {}
        for c in calls:
            lang = c.get("detected_language", "en-IN")
            lang_counts[lang] = lang_counts.get(lang, 0) + 1
        top_faqs = sorted(faqs, key=lambda f: f.get("ask_count", 0), reverse=True)[:5]
        return {
            "total_calls": total,
            "active_calls": active,
            "completed_calls": completed,
            "missed_or_failed_calls": failed,
            "avg_call_duration_seconds": round(sum(durations) / len(durations), 1) if durations else 0.0,
            "avg_response_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else 0.0,
            "language_distribution": lang_counts,
            "top_faqs": [{"question": f["question"], "ask_count": f.get("ask_count", 0)} for f in top_faqs],
            "enquiries_count": len(enquiries),
            "doctors_total": len(doctors),
            "doctors_present": sum(1 for d in doctors if d.get("is_present_today", True)),
            "appointments_today": sum(1 for a in apts if a.get("status") in ("booked", "checked_in", "completed")),
            "appointments_total": len(apts),
            "patients_count": len(patients),
            "unread_doctor_notifications": sum(1 for n in notifs if not n.get("is_read", False)),
        }

    async def purge_expired_transcripts(self) -> int:
        res = await self._run(lambda: self.client.rpc("purge_expired_call_data", {}).execute())
        return int(res.data or 0)


def hash_caller(phone: str) -> str:
    """One-way hash of caller phone number for repeat-caller correlation without storing raw PII."""
    return hashlib.sha256((phone or "").encode("utf-8")).hexdigest()[:24]


@lru_cache(maxsize=1)
def get_repository() -> DatabaseRepository:
    """Return SupabaseRepository when configured, otherwise InMemoryRepository for tests/local dev."""
    settings = get_settings()
    if not settings.use_mock_providers and settings.has_supabase_credentials:
        return SupabaseRepository(settings)
    return InMemoryRepository(settings)
