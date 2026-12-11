-- 003_seed_sample_college.sql
-- Clearly labelled SAMPLE college data for initial testing before real college documents are uploaded.

insert into public.colleges (
  id, name, short_name, tagline, description, address, city, state, pincode,
  directions, website_url, enquiry_email, enquiry_phone, office_hours, timings, accreditation
) values (
  '11111111-1111-1111-1111-111111111111',
  'Vidyapeeth Institute of Technology (SAMPLE DATA)',
  'VIT Pune Sample',
  'Excellence in Engineering, Management & Applied Sciences',
  'Vidyapeeth Institute of Technology is a sample autonomous engineering and management college used for demonstration until official college documents are uploaded.',
  'Survey No. 42, Knowledge Park Road, Baner',
  'Pune',
  'Maharashtra',
  '411045',
  'Located 4 km from Balewadi High Street and 14 km from Pune Junction Railway Station. PMPML bus routes 104 and 205 stop at Knowledge Park Gate.',
  'https://sample-college.example.edu.in',
  'admissions@sample-college.example.edu.in',
  '+91-20-55550100',
  'Monday to Saturday, 9:00 AM to 5:30 PM IST (Closed on Sundays and Public Holidays)',
  'Classes run Monday to Friday from 8:45 AM to 4:15 PM, with Saturday lab and club hours from 9:00 AM to 1:00 PM.',
  'NAAC A+ Accredited (Sample), AICTE Approved'
) on conflict (id) do nothing;

insert into public.courses (
  college_id, code, name, department, degree_level, duration_years, intake_capacity,
  eligibility, entrance_exam, annual_fee_inr, total_fee_inr, scholarship_info, placement_highlights, internship_info
) values
(
  '11111111-1111-1111-1111-111111111111',
  'BTECH-CSE',
  'B.Tech in Computer Science and Engineering',
  'Computer Science & Engineering',
  'UG',
  4.0,
  180,
  '10+2 with Physics, Chemistry, and Mathematics with minimum 50% aggregate (45% for reserved categories as per state norms).',
  'JEE Main or MHT-CET',
  145000,
  580000,
  'Merit scholarships up to 50% tuition waiver for students above 95 percentile in JEE Main/MHT-CET, plus state EBC/SC/ST scholarships.',
  'Sample 2025 placement data: 91% eligible students placed; median package 6.8 LPA; highest package 24 LPA.',
  'Mandatory 6-week summer internship after 6th semester and optional 6-month industry internship in 8th semester.'
),
(
  '11111111-1111-1111-1111-111111111111',
  'BTECH-AIML',
  'B.Tech in Artificial Intelligence and Machine Learning',
  'Artificial Intelligence & Data Science',
  'UG',
  4.0,
  120,
  '10+2 with Physics, Chemistry, and Mathematics with minimum 50% aggregate.',
  'JEE Main or MHT-CET',
  155000,
  620000,
  'Merit-cum-means scholarship up to 40% tuition fee waiver based on entrance score and family income.',
  'Sample 2025 placement data: 89% placed; median package 7.2 LPA.',
  'Industry AI research lab internships starting after 4th semester.'
),
(
  '11111111-1111-1111-1111-111111111111',
  'BTECH-ENTC',
  'B.Tech in Electronics and Telecommunication Engineering',
  'Electronics & Telecommunication',
  'UG',
  4.0,
  120,
  '10+2 with Physics, Chemistry, and Mathematics with minimum 50% aggregate.',
  'JEE Main or MHT-CET',
  135000,
  540000,
  'State government Post-Matric scholarships and institute merit awards available.',
  'Sample 2025 placement data: 84% placed across core VLSI, embedded systems, and IT recruiters.',
  'Summer internships with semiconductor and telecom partners.'
),
(
  '11111111-1111-1111-1111-111111111111',
  'MBA-TECH',
  'Master of Business Administration (MBA)',
  'Management Studies',
  'PG',
  2.0,
  120,
  'Recognized Bachelor degree in any discipline with minimum 50% aggregate (45% for reserved categories).',
  'CAT, CMAT, or MAH-MBA-CET',
  165000,
  330000,
  '25% tuition fee concession for CAT/CET 90+ percentile candidates.',
  'Sample 2025 placement data: 92% placed; median package 7.5 LPA.',
  'Compulsory 8-week corporate summer internship between 2nd and 3rd semester.'
)
on conflict (college_id, code) do nothing;

insert into public.faqs (college_id, category, language, question, answer, keywords) values
(
  '11111111-1111-1111-1111-111111111111',
  'Admissions',
  'en-IN',
  'What are the admission dates and deadlines for the upcoming academic year?',
  'Sample admission schedule: Online applications open on April 15, the last date to apply for merit counseling is June 30, and classes commence on August 1.',
  array['admission', 'dates', 'deadline', 'apply', 'schedule']
),
(
  '11111111-1111-1111-1111-111111111111',
  'Documents',
  'en-IN',
  'What documents are required for admission?',
  'Required documents include 10th and 12th marksheets, entrance exam scorecard (JEE Main, MHT-CET, CAT, or MAH-CET), Transfer Certificate, Migration Certificate if applicable, domicile or nationality certificate, caste and validity certificates if claiming reservation, and four passport-size photographs.',
  array['documents', 'marksheet', 'certificate', 'admission']
),
(
  '11111111-1111-1111-1111-111111111111',
  'Hostel & Transport',
  'en-IN',
  'Are hostel and college bus transportation facilities available?',
  'Yes. Sample campus facilities include separate boys and girls hostels with Wi-Fi, mess dining, 24/7 security, and medical room. Hostel fees are approximately 95,000 rupees per year including mess. College buses operate across 18 Pune city routes starting at 24,000 rupees per year.',
  array['hostel', 'transport', 'bus', 'mess', 'accommodation']
),
(
  '11111111-1111-1111-1111-111111111111',
  'Campus Life',
  'en-IN',
  'What sports, campus facilities, and cultural events are offered?',
  'The campus has a central library with 65,000 volumes, high-speed Wi-Fi labs, an auditorium, cricket and football grounds, basketball courts, and an annual cultural and technical festival called Aarohan.',
  array['sports', 'cultural', 'events', 'library', 'campus', 'facilities']
)
on conflict do nothing;

insert into public.agent_settings (
  college_id,
  agent_name,
  welcome_message,
  default_language,
  supported_languages,
  tts_voice,
  tts_model,
  stt_model,
  llm_model,
  max_call_duration_seconds,
  silence_timeout_seconds,
  office_hours,
  is_agent_available,
  enable_call_recording,
  enable_transcript_storage
) values (
  '11111111-1111-1111-1111-111111111111',
  'Aarohi',
  'Namaste! I am Aarohi, the AI admission assistant for Vidyapeeth Institute of Technology. You can speak with me in English, Hindi, or Marathi. How may I help you today?',
  'en-IN',
  array['en-IN', 'hi-IN', 'mr-IN'],
  'simran_en_customer',
  'bulbul:v4-flash',
  'saaras:v4',
  'gemini-3.1-flash-lite',
  600,
  12,
  'Mon-Sat 9:00 AM - 5:30 PM IST',
  true,
  false,
  false
) on conflict do nothing;
