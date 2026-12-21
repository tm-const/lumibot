import { version as frontendVersion } from "../package.json";
import React, {
  Suspense,
  lazy,
  useEffect,
  useLayoutEffect,
  useState,
  type FormEvent,
} from "react";
import { createRoot } from "react-dom/client";
import {
  QueryClient,
  QueryClientProvider,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  api,
  setSession,
  type Session,
  type Dataset,
  type DatasetSummary,
  type WorkspaceItem,
  ApiError,
} from "./api";
import { Card, Field, Loading, Notice, Empty } from "./components";
import type { TerminalContext } from "./context";
import "./style.css";
const Dashboard = lazy(() => import("./pages/Dashboard"));
const Markets = lazy(() => import("./pages/Markets"));
const Options = lazy(() => import("./pages/Options"));
const Workbench = lazy(() => import("./pages/Workbench"));
const Research = lazy(() => import("./pages/Research"));
const Testing = lazy(() => import("./pages/Testing"));
const Quantitative = lazy(() => import("./pages/Quantitative"));
const routes = [
  ["overview", "Overview", "01"],
  ["markets", "Markets", "02"],
  ["options", "Options chain", "03"],
  ["volatility", "Volatility", "04"],
  ["builder", "Strategy builder", "05"],
  ["scanner", "Strategy scanner", "06"],
  ["regimes", "Market regimes", "07"],
  ["backtests", "Backtesting", "08"],
  ["portfolio", "Portfolio", "09"],
  ["risk", "Risk management", "10"],
  ["ai", "AI research", "11"],
  ["library", "Research library", "12"],
  ["providers", "Data providers", "13"],
  ["system", "System health", "14"],
  ["settings", "Settings", "15"],
  ["testing", "Testing & replay", "16"],
  ["quantitative", "Quantitative laboratory", "17"],
] as const;
function Login() {
  const client = useQueryClient();
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  async function login(event: FormEvent) {
    event.preventDefault();
    setPending(true);
    setError("");
    try {
      const session = await api<Session>("/auth/login", { token });
      await client.cancelQueries({
        predicate: (q) => q.queryKey[0] !== "session",
      });
      client.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
      setSession(session);
      client.setQueryData(["session"], session);
      setToken("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not sign in");
    } finally {
      setPending(false);
    }
  }
  return (
    <main className="login-shell">
      <div className="login-brand">
        <span className="brand-mark">Q</span>QUANT / LAB
      </div>
      <Card title="Enter your research workspace">
        <p className="subtle">
          A self-hosted terminal for quantitative research, options and
          portfolio analysis.
        </p>
        <form onSubmit={login}>
          <Field label="Local access token">
            <input
              type="password"
              autoComplete="current-password"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              required
              minLength={32}
              autoFocus
            />
          </Field>
          <button className="primary" disabled={pending}>
            {pending ? "Signing in…" : "Open terminal"}
          </button>
        </form>
        {error && <Notice kind="error">{error}</Notice>}
        <p className="caption">
          Use the access token configured on your local server. Broker
          credentials are not needed for demonstration mode.
        </p>
      </Card>
      <p className="caption">
        Research stays separate from execution. Live order submission is
        disabled.
      </p>
    </main>
  );
}
function Terminal() {
  const client = useQueryClient();
  const session = useQuery({
    queryKey: ["session"],
    queryFn: () => api<Session>("/auth/session"),
    retry: false,
    staleTime: 60000,
  });
  const [route, setRoute] = useState(location.pathname.slice(1) || "overview");
  const [theme, setTheme] = useState<"dark" | "light">(() =>
    localStorage.getItem("quant-theme") === "light" ? "light" : "dark",
  );
  const [datasetId, setDatasetId] = useState("");
  const [symbol, setSymbol] = useState("DEMO");
  const [notice, setNotice] = useState("");
  const [mobileNav, setMobileNav] = useState(false);
  const [pollingSeconds, setPollingSeconds] = useState(3);
  useEffect(() => {
    setSession(session.data ?? null);
  }, [session.data]);
  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("quant-theme", theme);
  }, [theme]);
  useEffect(() => {
    const changed = () => setRoute(location.pathname.slice(1) || "overview");
    window.addEventListener("popstate", changed);
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMobileNav(false);
        document.querySelector<HTMLButtonElement>(".mobile-toggle")?.focus();
      }
      if ((event.metaKey || event.ctrlKey) && event.key === "k") {
        event.preventDefault();
        document.getElementById("symbol-search")?.focus();
      }
    };
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("popstate", changed);
      window.removeEventListener("keydown", key);
    };
  }, []);
  const datasets = useQuery({
    queryKey: ["datasets"],
    queryFn: () => api<Dataset[]>("/market/datasets"),
    enabled: !!session.data,
    staleTime: 60000,
  });
  useEffect(() => {
    if (datasets.data?.length && !datasets.data.some((d) => d.id === datasetId))
      setDatasetId(
        datasets.data.find((d) => d.title === "Options laboratory")?.id ??
          datasets.data[0].id,
      );
  }, [datasets.data, datasetId]);
  const summary = useQuery({
    queryKey: ["dataset", datasetId],
    queryFn: () => api<DatasetSummary>("/market/" + datasetId),
    enabled: !!session.data && !!datasetId,
    staleTime: 60000,
  });
  const library = useQuery({
    queryKey: ["library"],
    queryFn: () => api<WorkspaceItem[]>("/research"),
    enabled: !!session.data,
    staleTime: 15000,
  });
  const preferenceId = library.data?.find(
    (item) =>
      item.kind === "preferences" && item.owner === session.data?.user_id,
  )?.id;
  const preferences = useQuery({
    queryKey: ["preferences", preferenceId],
    queryFn: () => api<WorkspaceItem>("/research/" + preferenceId),
    enabled: !!preferenceId && !!session.data,
  });
  useEffect(() => {
    const value = preferences.data?.payload?.polling_seconds;
    if (
      typeof value === "number" &&
      Number.isFinite(value) &&
      value >= 1 &&
      value <= 60
    )
      setPollingSeconds(value);
  }, [preferences.data]);
  const navigate = (next: string) => {
    history.pushState({}, "", `/${next}`);
    setRoute(next);
    setMobileNav(false);
    setNotice("");
  };
  if (session.isPending)
    return (
      <main className="login-shell">
        <Loading />
      </main>
    );
  if (!session.data) return <Login />;
  const context: TerminalContext = {
    dataset: datasets.data?.find((d) => d.id === datasetId),
    summary: summary.data,
    symbol,
    setSymbol,
    asOf: summary.data?.as_of ?? "",
    session: session.data,
    theme,
    notify: setNotice,
    library: library.data ?? [],
    pollingSeconds,
    setPollingSeconds,
  };
  const title = routes.find((r) => r[0] === route)?.[1] ?? "Research workspace";
  async function logout() {
    await api("/auth/logout", {});
    await client.cancelQueries({
      predicate: (q) => q.queryKey[0] !== "session",
    });
    client.removeQueries({ predicate: (q) => q.queryKey[0] !== "session" });
    setSession(null);
    setPollingSeconds(3);
    client.setQueryData(["session"], null);
  }
  let page: React.ReactNode;
  if (route === "overview" || route === "portfolio" || route === "risk")
    page = <Dashboard context={context} route={route} />;
  else if (route === "markets" || route === "regimes")
    page = <Markets context={context} route={route} />;
  else if (["options", "volatility", "builder", "scanner"].includes(route))
    page = <Options context={context} route={route} />;
  else if (route === "backtests") page = <Workbench context={context} />;
  else if (route === "testing") page = <Testing context={context} />;
  else if (route === "quantitative") page = <Quantitative context={context} />;
  else page = <Research context={context} route={route} />;
  return (
    <div className="app" data-nav={mobileNav ? "open" : "closed"}>
      <a href="#main-content" className="skip-link">
        Skip to research content
      </a>
      <aside
        id="main-navigation"
        className="sidebar"
        aria-label="Main navigation"
      >
        <a
          href="/overview"
          className="brand"
          onClick={(e) => {
            e.preventDefault();
            navigate("overview");
          }}
        >
          <span className="brand-mark">Q</span>
          <span>
            QUANT <b>/ LAB</b>
            <small>RESEARCH TERMINAL</small>
          </span>
        </a>
        <div className="nav-caption">WORKSPACE</div>
        <nav>
          {routes.map(([path, label, index]) => (
            <a
              href={"/" + path}
              key={path}
              aria-current={route === path ? "page" : undefined}
              onClick={(e) => {
                e.preventDefault();
                navigate(path);
              }}
            >
              <span className="nav-number" aria-hidden="true">
                {index}
              </span>
              {label}
              {path === "ai" && (
                <small className="mini-label" aria-hidden="true">
                  INFO
                </small>
              )}
            </a>
          ))}
        </nav>
        <div className="sidebar-footer">
          <span className="status-dot" />
          LOCAL WORKSPACE<small>Research only · v{frontendVersion}</small>
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <button
            className="mobile-toggle"
            aria-label="Toggle navigation"
            aria-expanded={mobileNav}
            aria-controls="main-navigation"
            onClick={() => setMobileNav(!mobileNav)}
          >
            ☰
          </button>
          <div className="breadcrumb">
            Workspace <span>/</span> <strong>{title}</strong>
          </div>
          <div className="top-actions">
            <span className="session-role">{session.data.role}</span>
            <button
              className="quiet"
              aria-label={
                "Switch to " + (theme === "dark" ? "light" : "dark") + " theme"
              }
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            >
              {theme === "dark" ? "◐ Light" : "◑ Dark"}
            </button>
            <button className="quiet" onClick={logout}>
              Sign out
            </button>
          </div>
        </header>
        <div className="contextbar" role="region" aria-label="Research context">
          <span
            className={
              "environment " +
              (summary.data?.environment === "synthetic_demo"
                ? "demo"
                : "research")
            }
          >
            {summary.data?.environment === "synthetic_demo"
              ? "SYNTHETIC DEMO"
              : "RESEARCH"}
          </span>
          <label className="dataset-picker">
            <span className="sr-only">Dataset</span>
            <select
              value={datasetId}
              onChange={(e) => setDatasetId(e.target.value)}
            >
              {datasets.data?.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.title}
                </option>
              ))}
            </select>
          </label>
          <span className="context-source">
            {summary.data?.provider ?? "No dataset loaded"}
          </span>
          <span className="context-asof">
            Snapshot{" "}
            {summary.data?.as_of
              ? new Date(summary.data.as_of).toLocaleString()
              : "—"}
          </span>
          <span className="guard-status">● Submission disabled</span>
        </div>
        <main id="main-content" tabIndex={-1}>
          <div className="page-heading">
            <div>
              <p className="eyebrow">QUANTITATIVE RESEARCH</p>
              <h1>{title}</h1>
              <p className="subtitle">
                {route === "overview"
                  ? "Your portfolio, research and risk in one workspace."
                  : "Inspect evidence, compare assumptions and preserve reproducibility."}
              </p>
            </div>
            <div className="heading-action">
              <span className="snapshot-label">
                {summary.data?.event_count?.toLocaleString() ?? "—"}{" "}
                observations
              </span>
            </div>
          </div>
          {notice && (
            <Notice>
              {notice}
              <button
                className="quiet"
                aria-label="Dismiss notification"
                onClick={() => setNotice("")}
              >
                ×
              </button>
            </Notice>
          )}
          {datasets.isError && (
            <Notice kind="error">{datasets.error.message}</Notice>
          )}
          <Suspense fallback={<Loading />}>
            {!datasetId &&
            datasets.isSuccess &&
            !["settings", "system", "providers", "library", "ai"].includes(
              route,
            ) ? (
              <Empty title="No retained historical dataset">
                <p>
                  Load a licensed local dataset from Settings, or start the
                  isolated demonstration server.
                </p>
              </Empty>
            ) : (
              page
            )}
          </Suspense>
          <footer className="main-footer">
            <span>Quant / Lab · Research terminal</span>
            <span>
              USD · Theta/day · Vega & rho per percentage point · Explicit
              multipliers
            </span>
          </footer>
        </main>
      </div>
    </div>
  );
}
const client = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30000,
      refetchOnWindowFocus: false,
      retry: (count, error) =>
        !(error instanceof ApiError && error.status < 500) && count < 1,
    },
  },
});
createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={client}>
      <Terminal />
    </QueryClientProvider>
  </React.StrictMode>,
);
