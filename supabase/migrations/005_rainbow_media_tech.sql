-- Convert the bundled demo tenant to Rainbow Media Tech.
-- Existing enquiries/call records are retained; stale clinic knowledge is deactivated.
update public.clinics
set name = 'Rainbow Media Tech',
    short_name = 'RMT',
    tagline = 'Strategic marketing and technology partner',
    description = 'Marketing and technology solutions for business growth: digital marketing, creative production, websites, AI, and automation.',
    address = 'Office No. 213, Dhuri Commerce Plaza, opposite Navghar Bus Stand',
    city = 'Vasai East',
    state = 'Maharashtra',
    pincode = '401208',
    directions = 'Opposite Navghar Bus Stand',
    website_url = null,
    enquiry_email = null,
    enquiry_phone = '+91 98218 88853',
    office_hours = 'Not specified; confirm with the RMT team',
    timings = null,
    emergency_note = null
where id = '11111111-1111-1111-1111-111111111111';

update public.agent_settings
set agent_name = 'RMT Assistant',
    welcome_message = 'Thank you for calling Rainbow Media Tech. We help businesses grow through digital marketing, branding, video production, website development and AI-powered automation. I am the AI assistant at Rainbow Media Tech. How may I help you today?',
    office_hours = 'Not specified; confirm with the RMT team'
where college_id = '11111111-1111-1111-1111-111111111111';

update public.knowledge_documents
set is_active = false
where college_id = '11111111-1111-1111-1111-111111111111'
  and (title ilike '%clinic%' or title ilike '%college%' or title ilike '%doctor%');

update public.faqs
set is_active = false
where college_id = '11111111-1111-1111-1111-111111111111';
