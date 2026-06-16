export interface DashboardSummary {
  active_calls: number;
  calls_today: number;
  total_calls: number;
  avg_duration_secs: number;
  total_cost_usd: number;
  recent_activity: ActivityItem[];
  live_call_count: number;
}

export interface ActivityItem {
  event: string;
  detail: string;
  timestamp: string;
}

export interface LiveCallsResponse {
  count: number;
  calls: LiveCall[];
}

export interface LiveCall {
  call_sid: string;
  caller_number: string;
  called_number: string;
  duration_secs: number;
  turn_count: number;
  club_id?: number;
  course_id?: number;
  club_name?: string;
  course_name?: string;
  env_name?: string;
  call_stage?: string;
  last_tool?: string;
  last_tool_secs_ago?: number | null;
}

export interface CallLog {
  call_sid: string;
  caller_number: string;
  called_number: string;
  call_status: string;
  started_at: string;
  ended_at?: string;
  duration_secs?: number;
  total_tokens?: number;
  prompt_tokens?: number;
  completion_tokens?: number;
  estimated_cost_usd?: number;
  tts_provider?: string;
  tts_model?: string;
  tts_characters?: number;
  tts_cost_usd?: number;
  stt_provider?: string;
  stt_audio_secs?: number;
  stt_cost_usd?: number;
  twilio_cost_usd?: number;
  total_cost_usd?: number;
  recording_path?: string;
  club_id?: number;
  course_id?: number;
}

export interface CallTurn {
  role: string;
  content: string;
  timestamp?: string;
  turn_index?: number;
}

export interface CallDetail extends CallLog {
  turns: CallTurn[];
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface RegistryEntry {
  id: number;
  phone_number: string;
  friendly_number?: string;
  club_name: string;
  env_name?: string;
  dc_base_url?: string;
  club_id?: number;
  course_id?: number;
  twilio_sid?: string;
  registered_at?: string;
  status: string;
}

export interface CallStats {
  total_calls: number;
  total_prompt_tokens: number;
  total_completion_tokens: number;
  total_tokens: number;
  total_estimated_cost_usd: number;
  total_stt_cost_usd: number;
  total_tts_cost_usd: number;
  total_twilio_cost_usd: number;
  total_cost_usd: number;
  avg_duration_secs: number | null;
}

export interface ComboStatsItem {
  tts_provider: string;
  tts_model: string;
  stt_provider: string;
  call_count: number;
  avg_duration_secs: number;
  total_tokens: number;
  llm_cost_usd: number;
  tts_chars: number;
  tts_cost_usd: number;
  stt_secs: number;
  stt_cost_usd: number;
  twilio_cost_usd: number;
  total_cost_usd: number;
  avg_cost_per_call: number;
}

export interface CostByProviderResponse {
  llm: { total_prompt_tokens: number; total_completion_tokens: number; total_tokens: number; total_cost_usd: number };
  tts: { provider: string; call_count: number; total_chars: number; total_cost_usd: number }[];
  stt: { provider: string; call_count: number; total_secs: number; total_cost_usd: number }[];
  twilio: { total_cost_usd: number };
  grand_total_cost_usd: number;
}
