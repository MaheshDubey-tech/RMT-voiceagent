-- Move existing RMT installations off the obsolete preview model.
update public.agent_settings
set llm_model = 'gemini-3.1-flash-lite'
where llm_model is null or llm_model like 'gemini-3.8%';
