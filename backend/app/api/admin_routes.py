"""Protected Admin & Doctor Reception REST API routes and simulated test playground."""

import base64
import uuid
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field

from app.api.dependencies import AppContainer, get_container
from app.security.admin_auth import AdminPrincipal, require_roles
from app.security.sanitizer import mask_phone_number, sanitize_untrusted_text, validate_e164_phone
from app.telephony.audio_codec import pcm16_to_wav_bytes

router = APIRouter(prefix="/api/admin", tags=["admin"])

_READ_ROLES = ["viewer", "editor", "admin", "super_admin"]
_EDIT_ROLES = ["editor", "admin", "super_admin"]
_ADMIN_ROLES = ["admin", "super_admin"]


class CollegeUpdatePayload(BaseModel):
    name: Optional[str] = None
    short_name: Optional[str] = None
    tagline: Optional[str] = None
    description: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = None
    directions: Optional[str] = None
    website_url: Optional[str] = None
    enquiry_email: Optional[str] = None
    enquiry_phone: Optional[str] = None
    office_hours: Optional[str] = None
    timings: Optional[str] = None
    accreditation: Optional[str] = None


class DoctorPayload(BaseModel):
    name: str
    specialization: str
    qualification: str
    room_number: Optional[str] = "Room 101"
    consultation_fee_inr: int = Field(default=600, ge=0)
    available_days: List[str] = Field(default_factory=lambda: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"])
    slot_start: str = "09:30"
    slot_end: str = "13:30"
    evening_slot_start: Optional[str] = "17:00"
    evening_slot_end: Optional[str] = "20:30"
    slot_duration_minutes: int = Field(default=15, ge=5, le=60)
    is_present_today: bool = True
    availability_status: str = Field(
        default="available", pattern="^(available|in_consultation|on_leave|offline)$"
    )
    notify_phone: Optional[str] = None
    notify_email: Optional[str] = None
    notes: Optional[str] = None
    is_active: bool = True


class DoctorAvailabilityPatch(BaseModel):
    is_present_today: Optional[bool] = None
    availability_status: Optional[str] = Field(
        default=None, pattern="^(available|in_consultation|on_leave|offline)$"
    )


class AppointmentCreatePayload(BaseModel):
    doctor_id: str
    patient_name: str
    patient_phone: str
    patient_age: Optional[int] = None
    appointment_date: str = Field(default_factory=lambda: date.today().isoformat())
    appointment_time: str
    visit_reason: str
    preferred_language: str = "en-IN"
    consent_given: bool = True


class AppointmentPatchPayload(BaseModel):
    status: Optional[str] = Field(
        default=None, pattern="^(booked|checked_in|completed|cancelled|rescheduled|no_show)$"
    )
    appointment_date: Optional[str] = None
    appointment_time: Optional[str] = None


class CoursePayload(BaseModel):
    code: str
    name: str
    department: str
    degree_level: str = "UG"
    duration_years: float = 4.0
    intake_capacity: Optional[int] = None
    eligibility: str
    entrance_exam: Optional[str] = None
    annual_fee_inr: Optional[int] = None
    total_fee_inr: Optional[int] = None
    scholarship_info: Optional[str] = None
    placement_highlights: Optional[str] = None
    internship_info: Optional[str] = None
    is_active: bool = True


class FAQPayload(BaseModel):
    category: str = "General"
    language: str = "en-IN"
    question: str
    answer: str
    keywords: List[str] = Field(default_factory=list)
    is_approved: bool = True
    is_active: bool = True


class URLIngestPayload(BaseModel):
    title: str
    url: str
    category: str = "Website"
    language: str = "en-IN"
    is_approved: bool = True


class DocumentTogglePayload(BaseModel):
    is_approved: Optional[bool] = None
    is_active: Optional[bool] = None


class AgentSettingsPayload(BaseModel):
    agent_name: Optional[str] = None
    welcome_message: Optional[str] = None
    default_language: Optional[str] = None
    tts_voice: Optional[str] = None
    tts_model: Optional[str] = None
    stt_model: Optional[str] = None
    llm_model: Optional[str] = None
    max_call_duration_seconds: Optional[int] = Field(default=None, ge=60, le=3600)
    silence_timeout_seconds: Optional[int] = Field(default=None, ge=5, le=60)
    human_transfer_number: Optional[str] = None
    office_hours: Optional[str] = None
    is_agent_available: Optional[bool] = None
    enable_call_recording: Optional[bool] = None
    enable_transcript_storage: Optional[bool] = None
    transcript_retention_days: Optional[int] = Field(default=None, ge=1, le=365)


class EnquiryStatusPayload(BaseModel):
    status: str = Field(pattern="^(new|contacted|scheduled|closed)$")


class PlaygroundTurnPayload(BaseModel):
    session_id: Optional[str] = None
    message: str
    language: Optional[str] = None
    include_tts_audio: bool = False


_PLAYGROUND_STATES: Dict[str, Any] = {}


@router.get("/overview")
async def get_overview(
    principal: AdminPrincipal = Depends(require_roles(_READ_ROLES)),
    container: AppContainer = Depends(get_container),
):
    metrics = await container.repo.get_overview_metrics()
    metrics["live_active_ws_calls"] = container.session_manager.active_count
    return metrics


# --- Doctors & Live Availability ---


@router.get("/doctors")
async def list_doctors(
    principal: AdminPrincipal = Depends(require_roles(_READ_ROLES)),
    container: AppContainer = Depends(get_container),
):
    return {"doctors": await container.repo.list_doctors(active_only=False)}


@router.post("/doctors", status_code=status.HTTP_201_CREATED)
async def create_doctor(
    payload: DoctorPayload,
    principal: AdminPrincipal = Depends(require_roles(_EDIT_ROLES)),
    container: AppContainer = Depends(get_container),
):
    clinic = await container.repo.get_active_college()
    data = payload.model_dump()
    data["clinic_id"] = clinic["id"]
    created = await container.repo.create_doctor(data)
    await container.repo.log_audit("create_doctor", "doctors", created.get("id"), principal.email)
    return created


@router.put("/doctors/{doctor_id}")
async def update_doctor(
    doctor_id: str,
    payload: DoctorPayload,
    principal: AdminPrincipal = Depends(require_roles(_EDIT_ROLES)),
    container: AppContainer = Depends(get_container),
):
    updated = await container.repo.update_doctor(doctor_id, payload.model_dump())
    if not updated:
        raise HTTPException(status_code=404, detail="Doctor not found")
    return updated


@router.patch("/doctors/{doctor_id}/availability")
async def update_doctor_availability(
    doctor_id: str,
    payload: DoctorAvailabilityPatch,
    principal: AdminPrincipal = Depends(require_roles(_EDIT_ROLES)),
    container: AppContainer = Depends(get_container),
):
    patch = payload.model_dump()
    if patch.get("availability_status") in ("on_leave", "offline") and patch.get("is_present_today") is None:
        patch["is_present_today"] = False
    elif patch.get("availability_status") in ("available", "in_consultation") and patch.get("is_present_today") is None:
        patch["is_present_today"] = True

    updated = await container.repo.update_doctor(doctor_id, patch)
    if not updated:
        raise HTTPException(status_code=404, detail="Doctor not found")
    await container.repo.log_audit("update_doctor_availability", "doctors", doctor_id, principal.email, patch)
    return updated


@router.delete("/doctors/{doctor_id}")
async def delete_doctor(
    doctor_id: str,
    principal: AdminPrincipal = Depends(require_roles(_ADMIN_ROLES)),
    container: AppContainer = Depends(get_container),
):
    ok = await container.repo.delete_doctor(doctor_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Doctor not found")
    return {"deleted": True}


@router.get("/doctors/{doctor_id}/slots")
async def get_doctor_slots(
    doctor_id: str,
    appointment_date: Optional[str] = None,
    principal: AdminPrincipal = Depends(require_roles(_READ_ROLES)),
    container: AppContainer = Depends(get_container),
):
    target_date = appointment_date or date.today().isoformat()
    info = await container.repo.get_doctor_open_slots(doctor_id, target_date)
    if not info.get("found"):
        raise HTTPException(status_code=404, detail="Doctor not found")
    return info


# --- Appointments, Patients & Doctor Notifications ---


@router.get("/appointments")
async def list_appointments(
    date_filter: Optional[str] = None,
    doctor_id: Optional[str] = None,
    principal: AdminPrincipal = Depends(require_roles(_READ_ROLES)),
    container: AppContainer = Depends(get_container),
):
    apts = await container.repo.list_appointments(date_filter=date_filter, doctor_id=doctor_id)
    return {"appointments": apts}


@router.post("/appointments", status_code=status.HTTP_201_CREATED)
async def create_appointment(
    payload: AppointmentCreatePayload,
    principal: AdminPrincipal = Depends(require_roles(_EDIT_ROLES)),
    container: AppContainer = Depends(get_container),
):
    doctor = await container.repo.get_doctor(payload.doctor_id)
    if not doctor:
        raise HTTPException(status_code=404, detail="Doctor not found")
    clinic = await container.repo.get_active_college()

    patient = await container.repo.upsert_patient(
        {
            "clinic_id": clinic["id"],
            "full_name": payload.patient_name,
            "phone_number": payload.patient_phone,
            "age": payload.patient_age,
            "preferred_language": payload.preferred_language,
            "medical_notes": payload.visit_reason,
            "consent_given": payload.consent_given,
        }
    )
    try:
        apt = await container.repo.create_appointment(
            {
                "clinic_id": clinic["id"],
                "doctor_id": doctor["id"],
                "doctor_name": doctor["name"],
                "patient_id": patient["id"],
                "patient_name": patient["full_name"],
                "patient_phone_masked": patient["phone_masked"],
                "appointment_date": payload.appointment_date,
                "appointment_time": payload.appointment_time,
                "visit_reason": payload.visit_reason,
                "preferred_language": payload.preferred_language,
            }
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    await container.notifier.notify_appointment_event("new_appointment", doctor, patient, apt)
    return apt


@router.patch("/appointments/{appointment_id}")
async def update_appointment(
    appointment_id: str,
    payload: AppointmentPatchPayload,
    principal: AdminPrincipal = Depends(require_roles(_EDIT_ROLES)),
    container: AppContainer = Depends(get_container),
):
    updated = await container.repo.update_appointment(appointment_id, payload.model_dump())
    if not updated:
        raise HTTPException(status_code=404, detail="Appointment not found")
    if payload.status in ("cancelled", "rescheduled") and updated.get("doctor_id"):
        doc = await container.repo.get_doctor(updated["doctor_id"])
        if doc:
            await container.notifier.notify_appointment_event(
                f"appointment_{payload.status}",
                doc,
                {
                    "full_name": updated.get("patient_name", "Patient"),
                    "phone_masked": updated.get("patient_phone_masked", ""),
                },
                updated,
            )
    return updated


@router.get("/patients")
async def list_patients(
    principal: AdminPrincipal = Depends(require_roles(_READ_ROLES)),
    container: AppContainer = Depends(get_container),
):
    rows = await container.repo.list_patients()
    if principal.role == "viewer":
        for r in rows:
            r["phone_number"] = r.get("phone_masked") or mask_phone_number(r.get("phone_number", ""))
    return {"patients": rows}


@router.get("/notifications")
async def list_notifications(
    principal: AdminPrincipal = Depends(require_roles(_READ_ROLES)),
    container: AppContainer = Depends(get_container),
):
    return {"notifications": await container.repo.list_doctor_notifications()}


@router.post("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: str,
    principal: AdminPrincipal = Depends(require_roles(_READ_ROLES)),
    container: AppContainer = Depends(get_container),
):
    updated = await container.repo.mark_notification_read(notification_id)
    if not updated:
        raise HTTPException(status_code=404, detail="Notification not found")
    return updated


# --- Calls, Transcripts & Leads ---


@router.get("/calls")
async def list_calls(
    limit: int = 50,
    status_filter: Optional[str] = None,
    principal: AdminPrincipal = Depends(require_roles(_READ_ROLES)),
    container: AppContainer = Depends(get_container),
):
    calls = await container.repo.list_calls(limit=min(limit, 200), status=status_filter)
    return {"calls": calls}


@router.get("/calls/{call_uuid}/transcripts")
async def get_call_transcripts(
    call_uuid: str,
    principal: AdminPrincipal = Depends(require_roles(_ADMIN_ROLES)),
    container: AppContainer = Depends(get_container),
):
    call = await container.repo.get_call_by_uuid(call_uuid)
    if not call:
        raise HTTPException(status_code=404, detail="Call not found")
    if not call.get("consent_transcript_storage", False):
        return {
            "call_uuid": call_uuid,
            "retention_enabled": False,
            "transcripts": [],
            "notice": "Transcript storage is disabled or consent was not granted for this call.",
        }
    turns = await container.repo.get_call_transcripts(call_uuid)
    return {"call_uuid": call_uuid, "retention_enabled": True, "transcripts": turns}


@router.post("/calls/purge-expired")
async def purge_expired_transcripts(
    principal: AdminPrincipal = Depends(require_roles(_ADMIN_ROLES)),
    container: AppContainer = Depends(get_container),
):
    deleted = await container.repo.purge_expired_transcripts()
    await container.repo.log_audit(
        action="purge_expired_transcripts",
        resource_type="call_transcripts",
        actor_email=principal.email,
        details={"deleted_count": deleted},
    )
    return {"deleted_count": deleted}


@router.get("/enquiries")
async def list_enquiries(
    limit: int = 50,
    principal: AdminPrincipal = Depends(require_roles(_READ_ROLES)),
    container: AppContainer = Depends(get_container),
):
    rows = await container.repo.list_enquiries(limit=min(limit, 200))
    if principal.role == "viewer":
        for r in rows:
            r["contact_number"] = r.get("contact_number_masked") or mask_phone_number(r.get("contact_number", ""))
    return {"enquiries": rows}


@router.patch("/enquiries/{enquiry_id}")
async def update_enquiry_status(
    enquiry_id: str,
    payload: EnquiryStatusPayload,
    principal: AdminPrincipal = Depends(require_roles(_EDIT_ROLES)),
    container: AppContainer = Depends(get_container),
):
    updated = await container.repo.update_enquiry_status(enquiry_id, payload.status)
    if not updated:
        raise HTTPException(status_code=404, detail="Enquiry not found")
    return updated


@router.get("/college")
async def get_college(
    principal: AdminPrincipal = Depends(require_roles(_READ_ROLES)),
    container: AppContainer = Depends(get_container),
):
    return await container.repo.get_active_college()


@router.put("/college")
async def update_college(
    payload: CollegeUpdatePayload,
    principal: AdminPrincipal = Depends(require_roles(_ADMIN_ROLES)),
    container: AppContainer = Depends(get_container),
):
    clinic = await container.repo.get_active_college()
    updated = await container.repo.update_college(clinic["id"], payload.model_dump())
    await container.repo.log_audit("update_clinic", "clinics", clinic["id"], principal.email)
    return updated


@router.get("/courses")
async def list_courses(
    principal: AdminPrincipal = Depends(require_roles(_READ_ROLES)),
    container: AppContainer = Depends(get_container),
):
    return {"courses": await container.repo.list_courses(active_only=False)}


@router.post("/courses", status_code=status.HTTP_201_CREATED)
async def create_course(
    payload: CoursePayload,
    principal: AdminPrincipal = Depends(require_roles(_EDIT_ROLES)),
    container: AppContainer = Depends(get_container),
):
    clinic = await container.repo.get_active_college()
    data = payload.model_dump()
    data["college_id"] = clinic["id"]
    return await container.repo.create_course(data)


@router.delete("/courses/{course_id}")
async def delete_course(
    course_id: str,
    principal: AdminPrincipal = Depends(require_roles(_ADMIN_ROLES)),
    container: AppContainer = Depends(get_container),
):
    ok = await container.repo.delete_course(course_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Not found")
    return {"deleted": True}


@router.get("/faqs")
async def list_faqs(
    principal: AdminPrincipal = Depends(require_roles(_READ_ROLES)),
    container: AppContainer = Depends(get_container),
):
    return {"faqs": await container.repo.list_faqs(active_only=False)}


@router.post("/faqs", status_code=status.HTTP_201_CREATED)
async def create_faq(
    payload: FAQPayload,
    principal: AdminPrincipal = Depends(require_roles(_EDIT_ROLES)),
    container: AppContainer = Depends(get_container),
):
    clinic = await container.repo.get_active_college()
    data = payload.model_dump()
    data["college_id"] = clinic["id"]
    created = await container.repo.create_faq(data)
    await container.repo.log_audit("create_faq", "faqs", created.get("id"), principal.email)
    return created


@router.put("/faqs/{faq_id}")
async def update_faq(
    faq_id: str,
    payload: FAQPayload,
    principal: AdminPrincipal = Depends(require_roles(_EDIT_ROLES)),
    container: AppContainer = Depends(get_container),
):
    updated = await container.repo.update_faq(faq_id, payload.model_dump())
    if not updated:
        raise HTTPException(status_code=404, detail="FAQ not found")
    return updated


@router.delete("/faqs/{faq_id}")
async def delete_faq(
    faq_id: str,
    principal: AdminPrincipal = Depends(require_roles(_ADMIN_ROLES)),
    container: AppContainer = Depends(get_container),
):
    ok = await container.repo.delete_faq(faq_id)
    if not ok:
        raise HTTPException(status_code=404, detail="FAQ not found")
    return {"deleted": True}


@router.get("/knowledge/documents")
async def list_knowledge_documents(
    principal: AdminPrincipal = Depends(require_roles(_READ_ROLES)),
    container: AppContainer = Depends(get_container),
):
    return {"documents": await container.repo.list_knowledge_documents()}


@router.post("/knowledge/upload", status_code=status.HTTP_201_CREATED)
async def upload_knowledge_document(
    file: UploadFile = File(...),
    title: str = Form(...),
    category: str = Form("General"),
    language: str = Form("en-IN"),
    is_approved: bool = Form(True),
    principal: AdminPrincipal = Depends(require_roles(_EDIT_ROLES)),
    container: AppContainer = Depends(get_container),
):
    filename = file.filename or "upload.txt"
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "txt"
    if ext not in ("pdf", "csv", "txt", "md"):
        raise HTTPException(status_code=400, detail="Unsupported file type. Upload PDF, CSV, TXT, or MD.")
    raw_bytes = await file.read()
    if len(raw_bytes) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File size exceeds 15 MB limit.")

    source_type = "markdown" if ext == "md" else ext
    doc = await container.retriever.index_document(
        title=title,
        source_type=source_type,
        category=category,
        language=language,
        file_bytes=raw_bytes,
        source_uri=filename,
        is_approved=is_approved,
    )
    await container.repo.log_audit("upload_knowledge_doc", "knowledge_documents", doc.get("id"), principal.email)
    return doc


@router.post("/knowledge/url", status_code=status.HTTP_201_CREATED)
async def ingest_knowledge_url(
    payload: URLIngestPayload,
    principal: AdminPrincipal = Depends(require_roles(_EDIT_ROLES)),
    container: AppContainer = Depends(get_container),
):
    try:
        doc = await container.retriever.index_document(
            title=payload.title,
            source_type="url",
            category=payload.category,
            language=payload.language,
            url=payload.url,
            is_approved=payload.is_approved,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await container.repo.log_audit("ingest_knowledge_url", "knowledge_documents", doc.get("id"), principal.email)
    return doc


@router.post("/knowledge/documents/{doc_id}/reindex")
async def reindex_knowledge_document(
    doc_id: str,
    principal: AdminPrincipal = Depends(require_roles(_EDIT_ROLES)),
    container: AppContainer = Depends(get_container),
):
    try:
        return await container.retriever.reindex_document(doc_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.patch("/knowledge/documents/{doc_id}")
async def toggle_knowledge_document(
    doc_id: str,
    payload: DocumentTogglePayload,
    principal: AdminPrincipal = Depends(require_roles(_ADMIN_ROLES)),
    container: AppContainer = Depends(get_container),
):
    updated = await container.repo.update_knowledge_document(doc_id, payload.model_dump())
    if not updated:
        raise HTTPException(status_code=404, detail="Knowledge document not found")
    await container.repo.log_audit(
        "toggle_knowledge_doc", "knowledge_documents", doc_id, principal.email, payload.model_dump()
    )
    return updated


@router.get("/settings")
async def get_agent_settings(
    principal: AdminPrincipal = Depends(require_roles(_READ_ROLES)),
    container: AppContainer = Depends(get_container),
):
    return await container.repo.get_agent_settings()


@router.put("/settings")
async def update_agent_settings(
    payload: AgentSettingsPayload,
    principal: AdminPrincipal = Depends(require_roles(_ADMIN_ROLES)),
    container: AppContainer = Depends(get_container),
):
    data = payload.model_dump()
    if data.get("human_transfer_number"):
        try:
            data["human_transfer_number"] = validate_e164_phone(data["human_transfer_number"])
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    updated = await container.repo.update_agent_settings(data)
    await container.repo.log_audit("update_agent_settings", "agent_settings", updated.get("id"), principal.email)
    return updated


@router.post("/playground/turn")
async def playground_text_turn(
    payload: PlaygroundTurnPayload,
    principal: AdminPrincipal = Depends(require_roles(_READ_ROLES)),
    container: AppContainer = Depends(get_container),
):
    """Simulated receptionist turn for browser testing (tagged `is_simulated=True`)."""
    session_id = payload.session_id or f"sim-{uuid.uuid4()}"
    state = _PLAYGROUND_STATES.get(session_id)
    if state is None:
        state = await container.agent.create_state(
            call_uuid=session_id,
            initial_language=payload.language,
            consent_transcript_storage=False,
        )
        _PLAYGROUND_STATES[session_id] = state
        await container.repo.upsert_call(
            {
                "call_uuid": session_id,
                "caller_masked": "SIMULATED-ADMIN",
                "direction": "simulated",
                "status": "in_progress",
                "detected_language": state.current_language,
                "is_simulated": True,
                "consent_transcript_storage": False,
            }
        )

    clean_msg, _ = sanitize_untrusted_text(payload.message)
    output = await container.agent.process_turn(state, clean_msg, stt_language_code=payload.language)

    await container.repo.upsert_call(
        {
            "call_uuid": session_id,
            "status": "completed" if output.end_call_requested else "in_progress",
            "detected_language": output.language,
            "languages_used": state.languages_used,
            "avg_response_latency_ms": output.latency_ms,
            "ended_at": datetime.now(timezone.utc).isoformat() if output.end_call_requested else None,
            "is_simulated": True,
        }
    )

    audio_b64: Optional[str] = None
    if payload.include_tts_audio and output.reply_text:
        pcm_chunks = bytearray()
        async for chunk in container.tts.synthesize_stream(
            text=output.reply_text,
            language_code=output.language,
            output_codec="linear16",
            sample_rate=16000,
        ):
            pcm_chunks.extend(chunk)
        if pcm_chunks:
            wav_bytes = pcm16_to_wav_bytes(bytes(pcm_chunks), sample_rate=16000)
            audio_b64 = base64.b64encode(wav_bytes).decode("ascii")

    return {
        "session_id": session_id,
        "is_simulated": True,
        "reply_text": output.reply_text,
        "language": output.language,
        "grounded": output.grounded,
        "sources": output.sources,
        "latency_ms": output.latency_ms,
        "transfer_requested": output.transfer_requested,
        "end_call_requested": output.end_call_requested,
        "appointment_booked": output.appointment_booked,
        "doctor_notified": output.doctor_notified,
        "booking_code": output.booking_code,
        "injection_flagged": output.injection_flagged,
        "audio_wav_base64": audio_b64,
    }
