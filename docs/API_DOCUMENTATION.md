# API (base /api/v1, Bearer JWT except register/login/health)
Auth: POST auth/register|login|logout, GET auth/me
Providers: GET providers; POST providers/connect; POST providers/{id}/test|toggle;
DELETE providers/{id}; GET providers/{id}/models|quota
Models/styles: GET models?type=video|image|audio|llm; GET styles
Generations: POST generations {generation_type,prompt,routing_mode,allow_paid,
provider_id,model_id,aspect_ratio,duration,style,camera,image_url,...};
GET generations; GET generations/{id}; POST generations/{id}/cancel|retry
Prompts: POST prompts/enhance|story|storyboard {idea,style,allow_paid}
Projects: POST/GET projects; GET/PATCH/DELETE projects/{id}; POST projects/{id}/scenes
Media: POST uploads (multipart); GET media; GET media/{id}/download; DELETE media/{id};
POST editor/merge {media_ids[2+]}
Trends: GET trends?region=NP&category=20; GET trends/categories; POST trends/analyze|ideas
Usage: GET usage|usage/providers|usage/history; GET dashboard; GET health
Admin (role=admin): GET admin/overview|users|jobs|providers
Interactive OpenAPI: /docs
