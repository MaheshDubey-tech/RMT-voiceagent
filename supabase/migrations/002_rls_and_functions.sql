-- 002_rls_and_functions.sql
-- Row-Level Security policies, RBAC helper functions, pgvector search RPC, and retention cleanup

-- Helper: check if current authenticated Supabase user is an active admin with one of the allowed roles
create or replace function public.has_admin_role(allowed_roles text[])
returns boolean
language sql
stable
security definer
set search_path = public
as $$
  select exists (
    select 1
    from public.admin_users
    where auth_user_id = auth.uid()
      and is_active = true
      and role = any(allowed_roles)
  );
$$;

-- Vector similarity search RPC for RAG retrieval
create or replace function public.match_knowledge_chunks(
  query_embedding vector(768),
  match_count integer default 5,
  min_similarity float default 0.35,
  filter_college_id uuid default null,
  filter_language text default null
)
returns table (
  id uuid,
  document_id uuid,
  college_id uuid,
  content text,
  category text,
  language text,
  metadata jsonb,
  similarity float
)
language sql
stable
security definer
set search_path = public
as $$
  select
    kc.id,
    kc.document_id,
    kc.college_id,
    kc.content,
    kc.category,
    kc.language,
    kc.metadata,
    (1 - (kc.embedding <=> query_embedding))::float as similarity
  from public.knowledge_chunks kc
  join public.knowledge_documents kd on kd.id = kc.document_id
  where kc.is_approved = true
    and kc.is_active = true
    and kd.is_approved = true
    and kd.is_active = true
    and (filter_college_id is null or kc.college_id = filter_college_id)
    and (filter_language is null or kc.language = filter_language or kc.language = 'en-IN')
    and (1 - (kc.embedding <=> query_embedding)) >= min_similarity
  order by kc.embedding <=> query_embedding
  limit match_count;
$$;

-- Retention cleanup function for expired transcripts
create or replace function public.purge_expired_call_data()
returns integer
language plpgsql
security definer
set search_path = public
as $$
declare
  deleted_count integer;
begin
  delete from public.call_transcripts
  where expires_at is not null and expires_at <= now();
  get diagnostics deleted_count = row_count;
  return deleted_count;
end;
$$;

-- Enable RLS on every table (service_role bypasses RLS by design in Supabase)
alter table public.colleges enable row level security;
alter table public.courses enable row level security;
alter table public.faqs enable row level security;
alter table public.knowledge_documents enable row level security;
alter table public.knowledge_chunks enable row level security;
alter table public.calls enable row level security;
alter table public.call_transcripts enable row level security;
alter table public.enquiries enable row level security;
alter table public.agent_settings enable row level security;
alter table public.admin_users enable row level security;
alter table public.audit_logs enable row level security;

-- Read access for active admin roles (viewer, editor, admin, super_admin)
create policy "admins_read_colleges" on public.colleges
  for select using (public.has_admin_role(array['viewer', 'editor', 'admin', 'super_admin']));

create policy "admins_write_colleges" on public.colleges
  for all using (public.has_admin_role(array['admin', 'super_admin']))
  with check (public.has_admin_role(array['admin', 'super_admin']));

create policy "admins_read_courses" on public.courses
  for select using (public.has_admin_role(array['viewer', 'editor', 'admin', 'super_admin']));

create policy "editors_write_courses" on public.courses
  for all using (public.has_admin_role(array['editor', 'admin', 'super_admin']))
  with check (public.has_admin_role(array['editor', 'admin', 'super_admin']));

create policy "admins_read_faqs" on public.faqs
  for select using (public.has_admin_role(array['viewer', 'editor', 'admin', 'super_admin']));

create policy "editors_write_faqs" on public.faqs
  for all using (public.has_admin_role(array['editor', 'admin', 'super_admin']))
  with check (public.has_admin_role(array['editor', 'admin', 'super_admin']));

create policy "admins_read_kdocs" on public.knowledge_documents
  for select using (public.has_admin_role(array['viewer', 'editor', 'admin', 'super_admin']));

create policy "editors_write_kdocs" on public.knowledge_documents
  for all using (public.has_admin_role(array['editor', 'admin', 'super_admin']))
  with check (public.has_admin_role(array['editor', 'admin', 'super_admin']));

create policy "admins_read_kchunks" on public.knowledge_chunks
  for select using (public.has_admin_role(array['viewer', 'editor', 'admin', 'super_admin']));

create policy "editors_write_kchunks" on public.knowledge_chunks
  for all using (public.has_admin_role(array['editor', 'admin', 'super_admin']))
  with check (public.has_admin_role(array['editor', 'admin', 'super_admin']));

create policy "admins_read_calls" on public.calls
  for select using (public.has_admin_role(array['viewer', 'editor', 'admin', 'super_admin']));

create policy "admins_manage_calls" on public.calls
  for update using (public.has_admin_role(array['admin', 'super_admin']))
  with check (public.has_admin_role(array['admin', 'super_admin']));

create policy "admins_read_transcripts" on public.call_transcripts
  for select using (public.has_admin_role(array['admin', 'super_admin']));

create policy "admins_delete_transcripts" on public.call_transcripts
  for delete using (public.has_admin_role(array['admin', 'super_admin']));

create policy "admins_read_enquiries" on public.enquiries
  for select using (public.has_admin_role(array['viewer', 'editor', 'admin', 'super_admin']));

create policy "editors_update_enquiries" on public.enquiries
  for update using (public.has_admin_role(array['editor', 'admin', 'super_admin']))
  with check (public.has_admin_role(array['editor', 'admin', 'super_admin']));

create policy "admins_read_settings" on public.agent_settings
  for select using (public.has_admin_role(array['viewer', 'editor', 'admin', 'super_admin']));

create policy "admins_write_settings" on public.agent_settings
  for all using (public.has_admin_role(array['admin', 'super_admin']))
  with check (public.has_admin_role(array['admin', 'super_admin']));

create policy "self_or_super_read_admin_users" on public.admin_users
  for select using (
    auth_user_id = auth.uid()
    or public.has_admin_role(array['super_admin'])
  );

create policy "super_write_admin_users" on public.admin_users
  for all using (public.has_admin_role(array['super_admin']))
  with check (public.has_admin_role(array['super_admin']));

create policy "admins_read_audit_logs" on public.audit_logs
  for select using (public.has_admin_role(array['admin', 'super_admin']));
