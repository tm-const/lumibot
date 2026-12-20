import type { Dataset, DatasetSummary, Session, WorkspaceItem } from "./api";
export interface TerminalContext {
  dataset: Dataset | undefined;
  summary: DatasetSummary | undefined;
  symbol: string;
  setSymbol: (s: string) => void;
  asOf: string;
  session: Session;
  theme: "dark" | "light";
  notify: (s: string) => void;
  library: WorkspaceItem[];
  pollingSeconds: number;
  setPollingSeconds: (seconds: number) => void;
}
