-- 004_clinic_receptionist.sql
-- Doctor Receptionist schema: clinics, doctors, patients, appointments, doctor_notifications

create table if not exists public.clinics (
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
  office_hours text default 'Mon-Sat 9:00 AM - 8:30 PM IST',
  timings text,
  emergency_note text default 'For life-threatening emergencies, please call 108 or 112 or visit the nearest hospital emergency room immediately.',
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create trigger trg_clinics_updated_at
before update on public.clinics
for each row execute function public.set_updated_at();

create table if not exists public.doctors (
  id uuid primary key default gen_random_uuid(),
  clinic_id uuid not null references public.clinics(id) on delete cascade,
  name text not null,
  specialization text not null,
  qualification text not null,
  room_number text,
  consultation_fee_inr integer not null default 500,
  available_days text[] not null default array['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']::text[],
  slot_start text not null default '09:30',
  slot_end text not null default '13:30',
  evening_slot_start text default '17:00',
  evening_slot_end text default '20:30',
  slot_duration_minutes integer not null default 15,
  is_present_today boolean not null default true,
  availability_status text not null default 'available' check (
    availability_status in ('available', 'in_consultation', 'on_leave', 'offline')
  ),
  notify_phone text,
  notify_email text,
  notes text,
  is_active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_doctors_clinic_active on public.doctors (clinic_id, is_active, is_present_today);
create index if not exists idx_doctors_spec on public.doctors (specialization);

create trigger trg_doctors_updated_at
before update on public.doctors
for each row execute function public.set_updated_at();

create table if not exists public.patients (
  id uuid primary key default gen_random_uuid(),
  clinic_id uuid not null references public.clinics(id) on delete cascade,
  full_name text not null,
  phone_masked text not null,
  phone_number text not null,
  age integer,
  gender text,
  preferred_language text not null default 'en-IN',
  medical_notes text,
  consent_given boolean not null default true,
  last_visit_date date,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (clinic_id, phone_number)
);

create index if not exists idx_patients_phone on public.patients (phone_number);

create trigger trg_patients_updated_at
before update on public.patients
for each row execute function public.set_updated_at();

create table if not exists public.appointments (
  id uuid primary key default gen_random_uuid(),
  booking_code text not null unique,
  clinic_id uuid not null references public.clinics(id) on delete cascade,
  doctor_id uuid not null references public.doctors(id) on delete cascade,
  patient_id uuid not null references public.patients(id) on delete cascade,
  call_uuid text,
  appointment_date date not null,
  appointment_time text not null,
  visit_reason text not null,
  status text not null default 'booked' check (
    status in ('booked', 'checked_in', 'completed', 'cancelled', 'rescheduled', 'no_show')
  ),
  preferred_language text not null default 'en-IN',
  doctor_notified boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_appointments_doctor_date on public.appointments (doctor_id, appointment_date, status);
create index if not exists idx_appointments_patient on public.appointments (patient_id, appointment_date desc);

create trigger trg_appointments_updated_at
before update on public.appointments
for each row execute function public.set_updated_at();

create table if not exists public.doctor_notifications (
  id uuid primary key default gen_random_uuid(),
  clinic_id uuid not null references public.clinics(id) on delete cascade,
  doctor_id uuid not null references public.doctors(id) on delete cascade,
  appointment_id uuid references public.appointments(id) on delete set null,
  channel text not null default 'dashboard' check (channel in ('dashboard', 'sms', 'webhook', 'email')),
  delivery_status text not null default 'sent' check (delivery_status in ('pending', 'sent', 'failed')),
  title text not null,
  message text not null,
  is_read boolean not null default false,
  created_at timestamptz not null default now()
);

create index if not exists idx_doc_notif_doctor_created on public.doctor_notifications (doctor_id, created_at desc);

-- RLS Policies for Clinic Receptionist tables
alter table public.clinics enable row level security;
alter table public.doctors enable row level security;
alter table public.patients enable row level security;
alter table public.appointments enable row level security;
alter table public.doctor_notifications enable row level security;

create policy "admins_read_clinics" on public.clinics
  for select using (public.has_admin_role(array['viewer', 'editor', 'admin', 'super_admin']));
create policy "admins_write_clinics" on public.clinics
  for all using (public.has_admin_role(array['admin', 'super_admin']))
  with check (public.has_admin_role(array['admin', 'super_admin']));

create policy "admins_read_doctors" on public.doctors
  for select using (public.has_admin_role(array['viewer', 'editor', 'admin', 'super_admin']));
create policy "editors_write_doctors" on public.doctors
  for all using (public.has_admin_role(array['editor', 'admin', 'super_admin']))
  with check (public.has_admin_role(array['editor', 'admin', 'super_admin']));

create policy "admins_read_patients" on public.patients
  for select using (public.has_admin_role(array['editor', 'admin', 'super_admin']));
create policy "editors_write_patients" on public.patients
  for all using (public.has_admin_role(array['editor', 'admin', 'super_admin']))
  with check (public.has_admin_role(array['editor', 'admin', 'super_admin']));

create policy "admins_read_appointments" on public.appointments
  for select using (public.has_admin_role(array['viewer', 'editor', 'admin', 'super_admin']));
create policy "editors_write_appointments" on public.appointments
  for all using (public.has_admin_role(array['editor', 'admin', 'super_admin']))
  with check (public.has_admin_role(array['editor', 'admin', 'super_admin']));

create policy "admins_read_doctor_notifications" on public.doctor_notifications
  for select using (public.has_admin_role(array['viewer', 'editor', 'admin', 'super_admin']));
create policy "editors_write_doctor_notifications" on public.doctor_notifications
  for all using (public.has_admin_role(array['editor', 'admin', 'super_admin']))
  with check (public.has_admin_role(array['editor', 'admin', 'super_admin']));
