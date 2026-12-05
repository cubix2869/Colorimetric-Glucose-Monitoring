import { createContext, lazy, Suspense, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { loadResearchData, type ResearchData } from "./engine/data";
import { store, type Measurement, type Settings } from "./engine/store";
import { TelemetryHub } from "./engine/hub";
import { Icon, Loading } from "./ui/components";
import Home from "./screens/Home";
import Scan from "./screens/Scan";
import Results from "./screens/Results";
import History from "./screens/History";
import Trends from "./screens/Trends";
import SettingsScreen from "./screens/Settings";

const Devices = lazy(() => import("./screens/Devices"));
const ResearchLab = lazy(() => import("./screens/ResearchLab"));

export type Route = "home" | "scan" | "results" | "history" | "trends" | "devices" | "lab" | "settings";

interface Ctx {
  route: Route;
  go: (r: Route, sub?: string) => void;
  sub: string;
  settings: Settings;
  setSettings: (s: Settings) => void;
  data: ResearchData | null;
  dataError: unknown;
  history: Measurement[];
  refreshHistory: () => void;
  pending: Measurement | null;
  setPending: (m: Measurement | null) => void;
  pendingCrop: string | null;
  setPendingCrop: (s: string | null) => void;
  hub: TelemetryHub;
}

const AppCtx = createContext<Ctx | null>(null);
export const useApp = () => {
  const c = useContext(AppCtx);
  if (!c) throw new Error("AppCtx missing");
  return c;
};

const NAV: { id: Route; label: string; icon: () => ReactNode; mobile: boolean }[] = [
  { id: "home", label: "Home", icon: Icon.home, mobile: true },
  { id: "scan", label: "Scan", icon: Icon.scan, mobile: true },
  { id: "history", label: "History", icon: Icon.history, mobile: true },
  { id: "trends", label: "Trends", icon: Icon.trends, mobile: false },
  { id: "devices", label: "Devices", icon: Icon.devices, mobile: true },
  { id: "lab", label: "Research Lab", icon: Icon.lab, mobile: true },
  { id: "settings", label: "Settings", icon: Icon.settings, mobile: false },
];

function parseHash(): [Route, string] {
  const [r, sub = ""] = window.location.hash.replace(/^#\/?/, "").split("/");
  const ok = ["home", "scan", "results", "history", "trends", "devices", "lab", "settings"];
  return [(ok.includes(r) ? r : "home") as Route, sub];
}

export default function App() {
  const [[route, sub], setRoute] = useState<[Route, string]>(parseHash);
  const [settings, setSettingsState] = useState<Settings>(() => store.settings());
  const [data, setData] = useState<ResearchData | null>(null);
  const [dataError, setDataError] = useState<unknown>(null);
  const [history, setHistory] = useState<Measurement[]>(() => store.history());
  const [pending, setPending] = useState<Measurement | null>(null);
  const [pendingCrop, setPendingCrop] = useState<string | null>(null);
  const hub = useMemo(() => new TelemetryHub(), []);

  useEffect(() => {
    loadResearchData().then(setData, setDataError);
    const onHash = () => setRoute(parseHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    const apply = () => {
      const dark = settings.theme === "dark" || (settings.theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
      document.documentElement.dataset.theme = dark ? "dark" : "light";
    };
    apply();
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    mq.addEventListener("change", apply);
    return () => mq.removeEventListener("change", apply);
  }, [settings.theme]);

  const ctx: Ctx = {
    route, sub,
    go: (r, s = "") => { window.location.hash = `/${r}${s ? "/" + s : ""}`; window.scrollTo(0, 0); },
    settings,
    setSettings: (s) => { store.saveSettings(s); setSettingsState(s); },
    data, dataError,
    history,
    refreshHistory: () => setHistory(store.history()),
    pending, setPending, pendingCrop, setPendingCrop,
    hub,
  };

  const screen = (() => {
    switch (route) {
      case "scan": return <Scan />;
      case "results": return <Results />;
      case "history": return <History />;
      case "trends": return <Trends />;
      case "devices": return <Devices />;
      case "lab": return <ResearchLab />;
      case "settings": return <SettingsScreen />;
      default: return <Home />;
    }
  })();

  const navActive = route === "results" ? "scan" : route;
  return (
    <AppCtx.Provider value={ctx}>
      <div className="shell">
        <nav className="rail" aria-label="Primary">
          <div className="brand">
            <span className="brand-mark" aria-hidden />
            <div><div className="brand-name">Blood, Sweat &amp; Tears</div><div className="brand-sub">Glucose research platform 2.0</div></div>
          </div>
          {NAV.map((n) => (
            <button key={n.id} className="nav-item" aria-current={navActive === n.id ? "page" : undefined} onClick={() => ctx.go(n.id)}>
              <n.icon />{n.label}
            </button>
          ))}
          <div className="rail-foot">Research prototype. Not a medical device. Measures test-solution glucose, not blood glucose.</div>
        </nav>
        <main>
          <Suspense fallback={<div className="page"><Loading what="screen" /></div>}>{screen}</Suspense>
        </main>
        <nav className="tabbar" aria-label="Primary mobile">
          {NAV.filter((n) => n.mobile).map((n) => (
            <button key={n.id} className="nav-item" aria-current={navActive === n.id ? "page" : undefined} onClick={() => ctx.go(n.id)}>
              <n.icon /><span>{n.id === "lab" ? "Lab" : n.label}</span>
            </button>
          ))}
        </nav>
      </div>
    </AppCtx.Provider>
  );
}
