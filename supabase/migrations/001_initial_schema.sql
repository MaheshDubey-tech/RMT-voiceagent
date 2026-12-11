-- 001_initial_schema.sql
-- Production schema for AI College Enquiry Voice Agent
-- Requires PostgreSQL 15+ and pgvector extension (enabled on Supabase)

create extension if not exists "pgcrypto";
create extension if not exists "vector";

-- Helper trigger function to maintain updated_at timestamps
create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

-- 1. colleges
create table if not exists public.colleges (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  short_name text,
  tagline text,
  description text not null,
  address text,
  city text,
  state text,
  pincode text,
  directions text,
  website_url text,
  enquiry_email text,
  enquiry_phone text,
  office_hours text default 'Mon-Sat 9:00 AM - 5:30 PM IST',
  timings text,
  accreditation text,
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create trigger trg_colleges_updated_at
before update on public.colleges
for each row execute function public.set_updated_at();

-- 2. courses
create table if not exists public.courses (
  id uuid primary key default gen_random_uuid(),
  college_id uuid not null references public.colleges(id) on delete cascade,
  code text not null,
  name text not null,
  department text not null,
  degree_level text not null check (degree_level in ('UG', 'PG', 'Diploma', 'PhD', 'Certificate')),
  duration_years numeric(3,1) not null,
  intake_capacity integer,
  eligibility text not null,
  entrance_exam text,
  annual_fee_inr integer,
  total_fee_inr integer,
  scholarship_info text,
  placement_highlights text,
  internship_info text,
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (college_id, code)
);

create index if not exists idx_courses_college_active on public.courses (college_id, is_active);
create index if not exists idx_courses_department on public.courses (department);

create trigger trg_courses_updated_at
before update on public.courses
for each row execute function public.set_updated_at();

-- 3. faqs
create table if not exists public.faqs (
  id uuid primary key default gen_random_uuid(),
  college_id uuid not null references public.colleges(id) on delete cascade,
  category text not null default 'General',
  language text not null default 'en-IN',
  question text not null,
  answer text not null,
  keywords text[] not null default '{}',
  is_approved boolean not null default true,
  is_active boolean not null default true,
  ask_count integer not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_faqs_college_active on public.faqs (college_id, is_approved, is_active);
create index if not exists idx_faqs_category on public.faqs (category);

create trigger trg_faqs_updated_at
before update on public.faqs
for each row execute function public.set_updated_at();

-- 4. knowledge_documents
create table if not exists public.knowledge_documents (
  id uuid primary key default gen_random_uuid(),
  college_id uuid not null references public.colleges(id) on delete cascade,
  title text not null,
  source_type text not null check (source_type in ('pdf', 'txt', 'csv', 'url', 'markdown', 'manual')),
  source_uri text,
  category text not null default 'General',
  language text not null default 'en-IN',
  raw_content text,
  checksum text,
  chunk_count integer not null default 0,
  status text not null default 'pending' check (status in ('pending', 'processing', 'indexed', 'failed')),
  error_message text,
  is_approved boolean not null default true,
  is_active boolean not null default true,
  metadata jsonb not null default '{}'::jsonb,
  indexed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_kdocs_college_status on public.knowledge_documents (college_id, is_approved, is_active, status);

create trigger trg_knowledge_documents_updated_at
before update on public.knowledge_documents
for each row execute function public.set_updated_at();

-- 5. knowledge_chunks
create table if not exists public.knowledge_chunks (
  id uuid primary key default gen_random_uuid(),
  document_id uuid not null references public.knowledge_documents(id) on delete cascade,
  college_id uuid not null references public.colleges(id) on delete cascade,
  chunk_index integer not null,
  content text not null,
  token_estimate integer not null default 0,
  category text not null default 'General',
  language text not null default 'en-IN',
  metadata jsonb not null default '{}'::jsonb,
  embedding vector(768) not null,
  is_approved boolean not null default true,
  is_active boolean not null default true,
  created_at timestamptz not null default now()
);

create index if not exists idx_kchunks_doc on public.knowledge_chunks (document_id, chunk_index);
create index if not exists idx_kchunks_active on public.knowledge_chunks (college_id, is_approved, is_active);
create index if not exists idx_kchunks_embedding_hnsw
  on public.knowledge_chunks
  using hnsw (embedding vector_cosine_ops)
  with (m = 16, ef_construction = 64);

-- 6. calls
create table if not exists public.calls (
  id uuid primary key default gen_random_uuid(),
  call_uuid text not null unique,
  stream_id text,
  college_id uuid references public.colleges(id) on delete set null,
  caller_masked text not null,
  caller_hash text,
  to_number text,
  direction text not null default 'inbound' check (direction in ('inbound', 'outbound', 'simulated')),
  status text not null default 'initiated' check (
    status in ('initiated', 'in_progress', 'completed', 'transferred', 'failed', 'missed')
  ),
  detected_language text not null default 'en-IN',
  languages_used text[] not null default array['en-IN']::text[],
  started_at timestamptz not null default now(),
  ended_at timestamptz,
  duration_seconds integer not null default 0,
  avg_response_latency_ms integer,
  hangup_cause text,
  transferred_to text,
  call_summary text,
  consent_transcript_storage boolean not null default false,
  consent_recording boolean not null default false,
  is_simulated boolean not null default false,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_calls_started_at on public.calls (started_at desc);
create index if not exists idx_calls_status on public.calls (status);
create index if not exists idx_calls_language on public.calls (detected_language);

create trigger trg_calls_updated_at
before update on public.calls
for each row execute function public.set_updated_at();

-- 7. call_transcripts (stored ONLY when retention is enabled AND explicit consent obtained)
create table if not exists public.call_transcripts (
  id uuid primary key default gen_random_uuid(),
  call_id uuid not null references public.calls(id) on delete cascade,
  call_uuid text not null,
  turn_index integer not null,
  speaker text not null check (speaker in ('caller', 'agent', 'system')),
  language text not null default 'en-IN',
  content text not null,
  latency_ms integer,
  expires_at timestamptz,
  created_at timestamptz not null default now()
);

create index if not exists idx_transcripts_call_id on public.call_transcripts (call_id, turn_index);
create index if not exists idx_transcripts_expires_at on public.call_transcripts (expires_at) where expires_at is not null;

-- 8. enquiries
create table if not exists public.enquiries (
  id uuid primary key default gen_random_uuid(),
  college_id uuid references public.colleges(id) on delete set null,
  call_id uuid references public.calls(id) on delete set null,
  call_uuid text,
  caller_name text not null,
  contact_number_masked text not null,
  contact_number_encrypted_or_last4 text,
  contact_number text not null,
  interested_course text,
  enquiry_notes text not null,
  preferred_callback_time text,
  preferred_language text not null default 'en-IN',
  consent_given boolean not null default false,
  status text not null default 'new' check (status in ('new', 'contacted', 'scheduled', 'closed')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_enquiries_status on public.enquiries (status, created_at desc);

create trigger trg_enquiries_updated_at
before update on public.enquiries
for each row execute function public.set_updated_at();

-- 9. agent_settings
create table if not exists public.agent_settings (
  id uuid primary key default gen_random_uuid(),
  college_id uuid references public.colleges(id) on delete cascade,
  agent_name text not null default 'Aarohi',
  welcome_message text not null default 'Namaste! I am Aarohi, the AI admission assistant for Vidyapeeth Institute of Technology. How can I help you today? You can speak in English, Hindi, or Marathi.',
  default_language text not null default 'en-IN',
  supported_languages text[] not null default array['en-IN', 'hi-IN', 'mr-IN']::text[],
  tts_voice text not null default 'simran_en_customer',
  tts_model text not null default 'bulbul:v4-flash',
  stt_model text not null default 'saaras:v4',
  llm_model text not null default 'gemini-3.1-flash-lite',
  max_call_duration_seconds integer not null default 600,
  silence_timeout_seconds integer not null default 12,
  human_transfer_number text,
  office_hours text not null default 'Mon-Sat 9:00 AM - 5:30 PM IST',
  is_agent_available boolean not null default true,
  enable_call_recording boolean not null default false,
  enable_transcript_storage boolean not null default false,
  transcript_retention_days integer not null default 30,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create trigger trg_agent_settings_updated_at
before update on public.agent_settings
for each row execute function public.set_updated_at();

-- 10. admin_users
create table if not exists public.admin_users (
  id uuid primary key default gen_random_uuid(),
  auth_user_id uuid unique references auth.users(id) on delete cascade,
  email text not null unique,
  full_name text not null,
  role text not null default 'viewer' check (role in ('super_admin', 'admin', 'editor', 'viewer')),
  is_active boolean not null default true,
  last_login_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create trigger trg_admin_users_updated_at
before update on public.admin_users
for each row execute function public.set_updated_at();

-- 11. audit_logs
create table if not exists public.audit_logs (
  id uuid primary key default gen_random_uuid(),
  actor_id uuid references public.admin_users(id) on delete set null,
  actor_email text,
  action text not null,
  resource_type text not null,
  resource_id text,
  details jsonb not null default '{}'::jsonb,
  ip_address text,
  created_at timestamptz not null default now()
);

create index if not exists idx_audit_logs_created_at on public.audit_logs (created_at desc);
create index if not exists idx_audit_logs_resource on public.audit_logs (resource_type, resource_id);
