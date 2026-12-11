export interface AuthHeadersConfig {
  bearerToken?: string;
  adminSecret?: string;
}

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8000";

async function apiFetch<T>(
  path: string,
  auth: AuthHeadersConfig,
  init: RequestInit = {}
): Promise<T> {
  const headers = new Headers(init.headers || {});
  if (auth.bearerToken) {
    headers.set("Authorization", `Bearer ${auth.bearerToken}`);
  }
  if (auth.adminSecret) {
    headers.set("X-Admin-Secret", auth.adminSecret);
  }
  if (!(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers,
  });

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const errBody = await res.json();
      if (errBody?.detail) message = String(errBody.detail);
    } catch {
      // ignore non-json errors
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export interface OverviewMetrics {
  total_calls: number;
  active_calls: number;
  completed_calls: number;
  missed_or_failed_calls: number;
  avg_call_duration_seconds: number;
  avg_response_latency_ms: number;
  language_distribution: Record<string, number>;
  top_faqs: { question: string; ask_count: number }[];
  enquiries_count: number;
  live_active_ws_calls: number;
  doctors_total?: number;
  doctors_present?: number;
  appointments_today?: number;
  appointments_total?: number;
  patients_count?: number;
  unread_doctor_notifications?: number;
}

export interface HealthResponse {
  status: string;
  environment: string;
  active_calls: number;
  providers: Record<string, string>;
  models: Record<string, string>;
}

export interface DoctorItem {
  id: string;
  name: string;
  specialization: string;
  qualification: string;
  room_number?: string;
  consultation_fee_inr: number;
  available_days: string[];
  slot_start: string;
  slot_end: string;
  evening_slot_start?: string;
  evening_slot_end?: string;
  slot_duration_minutes: number;
  is_present_today: boolean;
  availability_status: "available" | "in_consultation" | "on_leave" | "offline";
  notify_phone?: string;
  notify_email?: string;
  notes?: string;
}

export interface AppointmentItem {
  id: string;
  booking_code: string;
  doctor_id: string;
  doctor_name?: string;
  patient_id: string;
  patient_name?: string;
  patient_phone_masked?: string;
  appointment_date: string;
  appointment_time: string;
  visit_reason: string;
  status: string;
  preferred_language: string;
  doctor_notified: boolean;
}

export interface PatientItem {
  id: string;
  full_name: string;
  phone_masked: string;
  phone_number: string;
  age?: number;
  gender?: string;
  preferred_language: string;
  medical_notes?: string;
  consent_given: boolean;
}

export interface DoctorNotificationItem {
  id: string;
  doctor_id: string;
  doctor_name?: string;
  appointment_id?: string;
  channel: string;
  delivery_status: string;
  title: string;
  message: string;
  is_read: boolean;
  created_at: string;
}

export interface CallItem {
  id: string;
  call_uuid: string;
  caller_masked: string;
  direction: string;
  status: string;
  detected_language: string;
  languages_used?: string[];
  started_at: string;
  duration_seconds: number;
  avg_response_latency_ms?: number | null;
  call_summary?: string | null;
  consent_transcript_storage: boolean;
  is_simulated: boolean;
}

export interface EnquiryItem {
  id: string;
  caller_name: string;
  contact_number_masked: string;
  contact_number: string;
  interested_course?: string;
  enquiry_notes: string;
  preferred_callback_time?: string;
  preferred_language: string;
  consent_given: boolean;
  status: string;
  created_at: string;
}

export interface KnowledgeDoc {
  id: string;
  title: string;
  source_type: string;
  source_uri?: string;
  category: string;
  language: string;
  chunk_count: number;
  status: string;
  is_approved: boolean;
  is_active: boolean;
  created_at: string;
}

export interface FAQItem {
  id?: string;
  category: string;
  language: string;
  question: string;
  answer: string;
  keywords: string[];
  is_approved: boolean;
  is_active: boolean;
  ask_count?: number;
}

export interface AgentSettings {
  agent_name: string;
  welcome_message: string;
  default_language: string;
  tts_voice: string;
  tts_model: string;
  stt_model: string;
  llm_model: string;
  max_call_duration_seconds: number;
  silence_timeout_seconds: number;
  human_transfer_number?: string | null;
  office_hours: string;
  is_agent_available: boolean;
  enable_call_recording: boolean;
  enable_transcript_storage: boolean;
  transcript_retention_days: number;
}

export interface CollegeProfile {
  id?: string;
  name: string;
  short_name?: string;
  tagline?: string;
  description: string;
  address?: string;
  city?: string;
  state?: string;
  pincode?: string;
  directions?: string;
  website_url?: string;
  enquiry_email?: string;
  enquiry_phone?: string;
  office_hours: string;
  timings?: string;
  accreditation?: string;
}

export const adminApi = {
  health: () => fetch(`${API_BASE_URL}/health`).then((r) => r.json() as Promise<HealthResponse>),
  overview: (auth: AuthHeadersConfig) => apiFetch<OverviewMetrics>("/api/admin/overview", auth),
  doctors: (auth: AuthHeadersConfig) => apiFetch<{ doctors: DoctorItem[] }>("/api/admin/doctors", auth),
  createDoctor: (auth: AuthHeadersConfig, body: Partial<DoctorItem>) =>
    apiFetch<DoctorItem>("/api/admin/doctors", auth, { method: "POST", body: JSON.stringify(body) }),
  updateDoctorAvailability: (
    auth: AuthHeadersConfig,
    id: string,
    body: { is_present_today?: boolean; availability_status?: string }
  ) =>
    apiFetch<DoctorItem>(`/api/admin/doctors/${id}/availability`, auth, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  appointments: (auth: AuthHeadersConfig) =>
    apiFetch<{ appointments: AppointmentItem[] }>("/api/admin/appointments", auth),
  createAppointment: (
    auth: AuthHeadersConfig,
    body: {
      doctor_id: string;
      patient_name: string;
      patient_phone: string;
      appointment_date: string;
      appointment_time: string;
      visit_reason: string;
    }
  ) => apiFetch<AppointmentItem>("/api/admin/appointments", auth, { method: "POST", body: JSON.stringify(body) }),
  updateAppointment: (auth: AuthHeadersConfig, id: string, body: { status?: string }) =>
    apiFetch<AppointmentItem>(`/api/admin/appointments/${id}`, auth, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  patients: (auth: AuthHeadersConfig) => apiFetch<{ patients: PatientItem[] }>("/api/admin/patients", auth),
  notifications: (auth: AuthHeadersConfig) =>
    apiFetch<{ notifications: DoctorNotificationItem[] }>("/api/admin/notifications", auth),
  markNotificationRead: (auth: AuthHeadersConfig, id: string) =>
    apiFetch<DoctorNotificationItem>(`/api/admin/notifications/${id}/read`, auth, { method: "POST" }),
  calls: (auth: AuthHeadersConfig) => apiFetch<{ calls: CallItem[] }>("/api/admin/calls", auth),
  transcripts: (auth: AuthHeadersConfig, callUuid: string) =>
    apiFetch<{
      call_uuid: string;
      retention_enabled: boolean;
      transcripts: Array<{ speaker: string; content: string; language: string; latency_ms?: number }>;
      notice?: string;
    }>(`/api/admin/calls/${encodeURIComponent(callUuid)}/transcripts`, auth),
  purgeExpired: (auth: AuthHeadersConfig) =>
    apiFetch<{ deleted_count: number }>("/api/admin/calls/purge-expired", auth, { method: "POST" }),
  enquiries: (auth: AuthHeadersConfig) => apiFetch<{ enquiries: EnquiryItem[] }>("/api/admin/enquiries", auth),
  updateEnquiryStatus: (auth: AuthHeadersConfig, id: string, status: string) =>
    apiFetch<EnquiryItem>(`/api/admin/enquiries/${id}`, auth, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  college: (auth: AuthHeadersConfig) => apiFetch<CollegeProfile>("/api/admin/college", auth),
  updateCollege: (auth: AuthHeadersConfig, body: Partial<CollegeProfile>) =>
    apiFetch<CollegeProfile>("/api/admin/college", auth, {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  faqs: (auth: AuthHeadersConfig) => apiFetch<{ faqs: FAQItem[] }>("/api/admin/faqs", auth),
  createFaq: (auth: AuthHeadersConfig, body: FAQItem) =>
    apiFetch<FAQItem>("/api/admin/faqs", auth, { method: "POST", body: JSON.stringify(body) }),
  deleteFaq: (auth: AuthHeadersConfig, id: string) =>
    apiFetch<{ deleted: boolean }>(`/api/admin/faqs/${id}`, auth, { method: "DELETE" }),
  documents: (auth: AuthHeadersConfig) =>
    apiFetch<{ documents: KnowledgeDoc[] }>("/api/admin/knowledge/documents", auth),
  uploadDocument: (auth: AuthHeadersConfig, formData: FormData) =>
    apiFetch<KnowledgeDoc>("/api/admin/knowledge/upload", auth, { method: "POST", body: formData }),
  ingestUrl: (auth: AuthHeadersConfig, body: { title: string; url: string; category: string; language: string }) =>
    apiFetch<KnowledgeDoc>("/api/admin/knowledge/url", auth, { method: "POST", body: JSON.stringify(body) }),
  reindexDocument: (auth: AuthHeadersConfig, id: string) =>
    apiFetch<KnowledgeDoc>(`/api/admin/knowledge/documents/${id}/reindex`, auth, { method: "POST" }),
  toggleDocument: (auth: AuthHeadersConfig, id: string, body: { is_approved?: boolean; is_active?: boolean }) =>
    apiFetch<KnowledgeDoc>(`/api/admin/knowledge/documents/${id}`, auth, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  settings: (auth: AuthHeadersConfig) => apiFetch<AgentSettings>("/api/admin/settings", auth),
  updateSettings: (auth: AuthHeadersConfig, body: Partial<AgentSettings>) =>
    apiFetch<AgentSettings>("/api/admin/settings", auth, { method: "PUT", body: JSON.stringify(body) }),
  playgroundTurn: (
    auth: AuthHeadersConfig,
    body: { session_id?: string; message: string; language?: string; include_tts_audio?: boolean }
  ) =>
    apiFetch<{
      session_id: string;
      is_simulated: boolean;
      reply_text: string;
      language: string;
      grounded: boolean;
      sources: Array<{ type: string; title: string; similarity: number }>;
      latency_ms: number;
      transfer_requested: boolean;
      end_call_requested: boolean;
      appointment_booked?: boolean;
      doctor_notified?: boolean;
      booking_code?: string | null;
      audio_wav_base64?: string | null;
    }>("/api/admin/playground/turn", auth, { method: "POST", body: JSON.stringify(body) }),
};
