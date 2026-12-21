/** Maintained typed API contract. Auth material is held in memory, never localStorage. */
export interface Envelope<T> {
  data: T;
  request_id: string;
  environment: "demo" | "research";
  currency: "USD";
  units: string;
}
export interface Session {
  user_id: string;
  role: "admin" | "researcher" | "viewer";
  csrf: string;
  expires_at?: string;
}
export interface Dataset {
  id: string;
  title: string;
  environment: string;
  expires_at: string;
}
export interface DatasetSummary {
  dataset_id: string;
  provider: string;
  environment: string;
  as_of: string;
  coverage_start: string;
  coverage_end: string;
  event_count: number;
  symbol_count: number;
  universe_policy: string;
  data_export_policy: string;
}
export interface WorkspaceItem {
  id: string;
  owner: string;
  kind: string;
  title: string;
  tags: string[];
  archived: boolean;
  payload?: Record<string, unknown>;
  retention_protected?: boolean;
}
export interface Job {
  id: string;
  operation: string;
  status: string;
  progress: number;
  error: string | null;
  created_at: string;
  finished_at: string | null;
  result?: Record<string, unknown>;
  request?: Record<string, unknown>;
}
export interface Greek {
  delta: number | null;
  gamma: number | null;
  theta: number | null;
  vega: number | null;
  rho: number | null;
}
export interface OptionRow {
  symbol: string;
  underlying: string;
  expiration: string;
  expires_at: string;
  strike: number;
  right: "call" | "put";
  bid: number | null;
  ask: number | null;
  midpoint: number | null;
  spread: number | null;
  last_trade: null;
  volume: number | null;
  open_interest: number | null;
  volume_date: string | null;
  open_interest_date: string | null;
  iv: number | null;
  greeks: Greek | null;
  intrinsic: number | null;
  midpoint_extrinsic: number | null;
  moneyness: string | null;
  dte: number;
  multiplier: number;
  quality: string[];
  event_time: string | null;
  available_at: string | null;
  analytics_time: string | null;
  source: string;
  nature: string[];
  quote: Record<string, unknown> | null;
}
export interface Candle {
  at: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}
export interface Regime {
  at: string;
  symbol: string;
  labels: string[];
  strength: Record<string, number>;
  indicators: Record<string, number | null>;
  quality: string[];
  explanation: string[];
  ruleset_version: string;
  dataset_id: string;
}
export interface MarketView {
  symbol: string;
  candles: Candle[];
  indicators: Array<Record<string, number | string | null>>;
  source: string;
  as_of: string;
  regime: Regime;
  raw_bar_count: number;
  methodology: string;
  last_quote: { values: { bid: number; ask: number } } | null;
}
export interface Strategy {
  strategy_id: string;
  name: string;
  description: string;
  proposal_builder: boolean;
  execution_eligible: false;
  validation_status: string;
  entry_conditions: string[];
  exit_conditions: string[];
  legs: Array<{ right: "call" | "put" | null; ratio: number; side: string }>;
}
export interface Payoff {
  estimated_entry_cash_outlay: number;
  maximum_profit: number | null;
  maximum_loss: number | null;
  fees: number;
  break_even_prices: number[];
  scenarios: Array<{ underlying_price: number; pnl: number }>;
  warnings: string[];
  profit_unbounded: boolean;
  loss_unbounded: boolean;
}
export interface Analysis {
  construction: {
    status: string;
    proposal: Record<string, unknown> | null;
    diagnostics: string[];
    rejected: Record<string, string[]>;
  };
  payoff: Payoff | null;
  local_model_greeks: Greek | null;
  model_assumptions: { expires_at: string };
  warnings: string[];
  execution_eligible: false;
  local_model_values: Record<
    string,
    { theoretical_value: number; inputs: Record<string, unknown> }
  >;
}
export interface Scenario {
  grid: Array<{
    spot: number;
    volatility: number;
    elapsed_days: number;
    estimated_pnl: number;
    theoretical_value: number;
    greeks: Greek | null;
  }>;
  payoff: Payoff;
  model: string;
  execution_eligible: false;
}
export interface MetricReport {
  metrics: Record<string, number | null>;
  undefined: Record<string, string>;
  sample_count: number;
  trade_count: number;
  periods_per_year: number;
  convention: string;
}
export interface Portfolio {
  environment: string;
  synthetic: boolean;
  as_of: string;
  nav: number;
  cash: number;
  available_capital: number;
  realized_pnl: number;
  unrealized_pnl: number;
  metrics: MetricReport;
  drawdown: Array<{ at: string; drawdown: number }>;
  equity: Array<{
    at: string;
    equity: number;
    capital_used: number;
    gross_exposure: number;
  }>;
  exposures: {
    drawdown: number;
    reserved_capital: number;
    cash: number;
    buying_power: number;
    by_underlying: Record<string, number>;
    by_sector: Record<string, number>;
  };
  greeks_by_underlying: Record<string, Greek>;
  trades: Array<{
    opened_at: string;
    closed_at: string;
    net_pnl: number;
    strategy_id: string;
    lot_id: string;
  }>;
  positions: Record<string, unknown>[];
  risk_rejections: Array<Record<string, unknown>>;
  warnings: string[];
  run_id: string;
  correlations: Record<string, Record<string, number | null>>;
}
export interface System {
  version: string;
  lumibot: string;
  quantstats_lumi: string;
  database: string;
  queue: Record<string, number>;
  worker: string;
  capabilities: Array<{ id: string; status: string; detail: string }>;
  api_latency_ms: number[];
  paper_endpoint: string;
  live_order_submission: false;
  paper_order_submission: false;
}
let csrf = "";
export function setSession(value: Session | null) {
  csrf = value?.csrf ?? "";
}
export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public requestId: string,
  ) {
    super(message);
  }
}
export async function api<T>(
  path: string,
  body?: unknown,
  method?: string,
  headers?: Record<string, string>,
): Promise<T> {
  const verb = method ?? (body === undefined ? "GET" : "POST");
  const response = await fetch("/api/v1" + path, {
    method: verb,
    credentials: "same-origin",
    headers: {
      "Content-Type": "application/json",
      ...(["GET", "HEAD", "OPTIONS"].includes(verb.toUpperCase())
        ? {}
        : { "X-CSRF-Token": csrf }),
      ...headers,
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const json: Envelope<T> & { error?: { message: string } } =
    await response.json();
  if (!response.ok)
    throw new ApiError(
      response.status,
      json.error?.message ?? "Request failed",
      json.request_id,
    );
  return json.data;
}
export const query = (
  values: Record<string, string | number | boolean | undefined>,
) =>
  new URLSearchParams(
    Object.entries(values)
      .filter(
        (entry): entry is [string, string | number | boolean] =>
          entry[1] !== undefined,
      )
      .map(([key, value]) => [key, String(value)]),
  ).toString();
export async function submitJob(body: Record<string, unknown>) {
  return api<Job>("/jobs", body, "POST", {
    "Idempotency-Key": crypto.randomUUID(),
  });
}
