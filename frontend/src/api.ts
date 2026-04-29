// API 클라이언트 — fetch wrapper + 타입.

export type Site = {
  site_no: string;
  name: string;
  area_code: string | null;
  area_name: string | null;
  active: boolean;
};
export type Movie = {
  mov_no: string;
  name: string;
  eng_name: string | null;
  rating_code: string | null;
  duration_min: number | null;
  poster_filename: string | null;
  active: boolean;
};
export type Category = {
  code: string;
  name: string;
  keywords: string[];
  active: boolean;
};
export type CatalogChange = {
  id: number;
  ts: string;
  entity_type: "site" | "movie" | "category";
  entity_id: string;
  change_type: "added" | "removed" | "renamed";
  old_value: string | null;
  new_value: string | null;
};
export type Monitor = {
  id: number;
  name: string;
  active: boolean;
  site_no: string;
  site_name: string | null;
  mov_no: string;
  movie_name: string | null;
  category_code: string | null;
  category_name: string | null;
  poll_interval_sec: number;
  notification_channel: string | null;
  partial_min_dates_to_check: number;
  partial_skip_divisor: number;
  created_at: string;
  updated_at: string;
  last_snapshot?: { n_dates: number; n_shows: number; last_date: string } | null;
  runtime_stats?: {
    succ_count: number;
    fail_count: number;
    last_success_at: string | null;
    last_error_msg: string;
  };
};
export type MonitorRun = {
  id: number;
  ts: string;
  status: "success" | "fail" | "partial_skip";
  shows_count: number;
  date_range_start: string | null;
  date_range_end: string | null;
  cycle_dur_sec: number;
  error_message: string | null;
};
export type Alert = {
  id: number;
  ts: string;
  kind: string;
  title: string;
  body: string;
  channel: string | null;
  sent: boolean;
};
export type HealthInfo = {
  now: string;
  scheduler_running: boolean;
  scheduler_jobs: { id: string; next_run_time: string | null }[];
  active_monitors: number;
  last_run: { ts: string; status: string } | null;
  settings: {
    monitor_poll_interval_sec: number;
    catalog_refresh_cron: string;
    ntfy_topic_set: boolean;
    /** 실제 발송에 쓰일 토픽 (UI AppSettings 우선, env fallback). 미설정이면 빈 문자열 */
    ntfy_topic?: string;
    /** env (NTFY_TOPIC) 만으로 본 설정 여부 — UI 가 settings.ntfy_topic 으로 override 했는지 구분 */
    ntfy_topic_env_set?: boolean;
  };
};

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) {
    const text = await r.text();
    throw new Error(`${method} ${path} → ${r.status}: ${text}`);
  }
  return r.json();
}

export type ValidateResult = {
  ok: boolean;
  site_name: string | null;
  movie_name: string | null;
  category_name: string | null;
  total_shows: number;
  matched_shows: number;
  n_dates: number;
  date_range: string | null;
  sample_halls: string[];
  warning: string | null;
};

export type AppSettings = {
  poll_mode: "relaxed" | "balanced" | "sharp" | "custom";
  poll_interval_sec: number;
  quiet_hours_enabled: boolean;
  quiet_hours_start: string;
  quiet_hours_end: string;
  channel: "ntfy" | "discord" | "slack";
  ntfy_topic: string;
  discord_webhook: string;
  slack_webhook: string;
  alert_kinds: {
    new_show: boolean;
    date_extension: boolean;
    sold_out: boolean;
    heartbeat_ok: boolean;
    partial_warn: boolean;
  };
  message_tone: "concise" | "detailed" | "casual";
  message_emoji: boolean;
  retention_runs_per_monitor: number;
  theme: "dark" | "light" | "auto";
};

export const api = {
  // catalog
  sites: () => req<Site[]>("GET", "/api/catalog/sites"),
  movies: (q?: string) =>
    req<Movie[]>("GET", `/api/catalog/movies${q ? `?q=${encodeURIComponent(q)}` : ""}`),
  categories: () => req<Category[]>("GET", "/api/catalog/categories"),
  changes: (limit = 50) => req<CatalogChange[]>("GET", `/api/catalog/changes?limit=${limit}`),
  refreshCatalog: () => req<{ queued: boolean }>("POST", "/api/catalog/refresh"),

  // monitors
  listMonitors: () => req<Monitor[]>("GET", "/api/monitors"),
  getMonitor: (id: number) => req<Monitor>("GET", `/api/monitors/${id}`),
  createMonitor: (m: {
    name: string;
    site_no: string;
    mov_no: string;
    category_code?: string | null;
    poll_interval_sec?: number;
    notification_channel?: string | null;
    partial_min_dates_to_check?: number;
    partial_skip_divisor?: number;
  }) => req<{ id: number }>("POST", "/api/monitors", m),
  validateCombo: (m: { site_no: string; mov_no: string; category_code?: string | null }) =>
    req<ValidateResult>("POST", "/api/monitors/validate", m),
  updateMonitor: (id: number, m: any) => req<{ ok: boolean }>("PUT", `/api/monitors/${id}`, m),
  deleteMonitor: (id: number) => req<{ ok: boolean }>("DELETE", `/api/monitors/${id}`),
  startMonitor: (id: number) => req<{ ok: boolean }>("POST", `/api/monitors/${id}/start`),
  stopMonitor: (id: number) => req<{ ok: boolean }>("POST", `/api/monitors/${id}/stop`),
  pollNow: (id: number) => req<{ queued: boolean }>("POST", `/api/monitors/${id}/poll-now`),
  monitorRuns: (id: number, limit = 50) =>
    req<MonitorRun[]>("GET", `/api/monitors/${id}/runs?limit=${limit}`),
  latestShows: (id: number) =>
    req<{ ts: string | null; shows: Array<{ date: string; time: string; hall: string; prod_name: string; free: number; total: number }> }>(
      "GET", `/api/monitors/${id}/latest-shows`),
  monitorAlerts: (id: number, limit = 30) =>
    req<Alert[]>("GET", `/api/monitors/${id}/alerts?limit=${limit}`),

  // health
  health: () => req<HealthInfo>("GET", "/api/health"),

  // settings
  getSettings: () => req<AppSettings>("GET", "/api/settings"),
  updateSettings: (patch: Partial<AppSettings>) =>
    req<AppSettings>("PUT", "/api/settings", patch),
  resetSettings: () => req<AppSettings>("POST", "/api/settings/reset"),
  testSendNotification: (payload?: { topic_override?: string }) =>
    req<{ ok: boolean; channel: string; reason?: string; topic?: string }>(
      "POST", "/api/settings/test-send", payload || {}),
};
