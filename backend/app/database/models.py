"""Pydantic data models shared across clinic reception, telephony, RAG, and database layers."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class CollegeProfile(BaseModel):
    """Clinic / institution profile record."""

    id: Optional[str] = None
    name: str
    short_name: Optional[str] = None
    tagline: Optional[str] = None
    description: str
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = None
    directions: Optional[str] = None
    website_url: Optional[str] = None
    enquiry_email: Optional[str] = None
    enquiry_phone: Optional[str] = None
    office_hours: str = "Mon-Sat 9:30 AM - 8:30 PM IST"
    timings: Optional[str] = None
    accreditation: Optional[str] = None
    is_active: bool = True


class DoctorRecord(BaseModel):
    id: Optional[str] = None
    clinic_id: Optional[str] = None
    name: str
    specialization: str
    qualification: str
    room_number: Optional[str] = None
    consultation_fee_inr: int = 500
    available_days: List[str] = Field(default_factory=lambda: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"])
    slot_start: str = "09:30"
    slot_end: str = "13:30"
    evening_slot_start: Optional[str] = "17:00"
    evening_slot_end: Optional[str] = "20:30"
    slot_duration_minutes: int = 15
    is_present_today: bool = True
    availability_status: str = "available"
    notify_phone: Optional[str] = None
    notify_email: Optional[str] = None
    notes: Optional[str] = None
    is_active: bool = True


class PatientRecord(BaseModel):
    id: Optional[str] = None
    clinic_id: Optional[str] = None
    full_name: str
    phone_masked: str
    phone_number: str
    age: Optional[int] = None
    gender: Optional[str] = None
    preferred_language: str = "en-IN"
    medical_notes: Optional[str] = None
    consent_given: bool = True


class AppointmentRecord(BaseModel):
    id: Optional[str] = None
    booking_code: str
    clinic_id: Optional[str] = None
    doctor_id: str
    doctor_name: Optional[str] = None
    patient_id: str
    patient_name: Optional[str] = None
    patient_phone_masked: Optional[str] = None
    call_uuid: Optional[str] = None
    appointment_date: str
    appointment_time: str
    visit_reason: str
    status: str = "booked"
    preferred_language: str = "en-IN"
    doctor_notified: bool = False


class DoctorNotificationRecord(BaseModel):
    id: Optional[str] = None
    clinic_id: Optional[str] = None
    doctor_id: str
    doctor_name: Optional[str] = None
    appointment_id: Optional[str] = None
    channel: str = "dashboard"
    delivery_status: str = "sent"
    title: str
    message: str
    is_read: bool = False


class CourseRecord(BaseModel):
    id: Optional[str] = None
    college_id: str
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


class FAQRecord(BaseModel):
    id: Optional[str] = None
    college_id: str
    category: str = "General"
    language: str = "en-IN"
    question: str
    answer: str
    keywords: List[str] = Field(default_factory=list)
    is_approved: bool = True
    is_active: bool = True
    ask_count: int = 0


class KnowledgeDocumentRecord(BaseModel):
    id: Optional[str] = None
    college_id: str
    title: str
    source_type: str
    source_uri: Optional[str] = None
    category: str = "General"
    language: str = "en-IN"
    raw_content: Optional[str] = None
    checksum: Optional[str] = None
    chunk_count: int = 0
    status: str = "pending"
    error_message: Optional[str] = None
    is_approved: bool = True
    is_active: bool = True
    metadata: Dict[str, Any] = Field(default_factory=dict)


class KnowledgeChunkMatch(BaseModel):
    id: str
    document_id: str
    content: str
    category: str = "General"
    language: str = "en-IN"
    similarity: float
    metadata: Dict[str, Any] = Field(default_factory=dict)


class CallRecord(BaseModel):
    id: Optional[str] = None
    call_uuid: str
    stream_id: Optional[str] = None
    college_id: Optional[str] = None
    caller_masked: str
    caller_hash: Optional[str] = None
    to_number: Optional[str] = None
    direction: str = "inbound"
    status: str = "initiated"
    detected_language: str = "en-IN"
    languages_used: List[str] = Field(default_factory=lambda: ["en-IN"])
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    duration_seconds: int = 0
    avg_response_latency_ms: Optional[int] = None
    hangup_cause: Optional[str] = None
    transferred_to: Optional[str] = None
    call_summary: Optional[str] = None
    consent_transcript_storage: bool = False
    consent_recording: bool = False
    is_simulated: bool = False
    metadata: Dict[str, Any] = Field(default_factory=dict)


class EnquiryCreate(BaseModel):
    college_id: Optional[str] = None
    call_id: Optional[str] = None
    call_uuid: Optional[str] = None
    caller_name: str
    contact_number: str
    interested_course: Optional[str] = None
    enquiry_notes: str
    preferred_callback_time: Optional[str] = None
    preferred_language: str = "en-IN"
    consent_given: bool = False


class AgentSettingsRecord(BaseModel):
    id: Optional[str] = None
    college_id: Optional[str] = None
    agent_name: str = "RMT Assistant"
    welcome_message: str = (
        "Thank you for calling Rainbow Media Tech. We help businesses grow through marketing, creative production, websites, AI, and automation. "
        "I'm the AI assistant at Rainbow Media Tech. How may I help you today?"
    )
    default_language: str = "en-IN"
    supported_languages: List[str] = Field(default_factory=lambda: ["en-IN", "hi-IN", "mr-IN"])
    tts_voice: str = "simran_en_customer"
    tts_model: str = "bulbul:v4-flash"
    stt_model: str = "saaras:v4"
    llm_model: str = "gemini-3.1-flash-lite"
    max_call_duration_seconds: int = 600
    silence_timeout_seconds: int = 12
    human_transfer_number: Optional[str] = None
    office_hours: str = "Mon-Sat 9:30 AM - 8:30 PM IST"
    is_agent_available: bool = True
    enable_call_recording: bool = False
    enable_transcript_storage: bool = False
    transcript_retention_days: int = 30
