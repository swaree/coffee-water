import type { ColourMode, Filters, HardnessUnit } from "./logic";
import type { Language } from "./i18n";

export type Panel =
  | { kind: "selector" }
  | { kind: "search"; query: string }
  | { kind: "municipality"; code: string }
  | { kind: "network"; id: string; back: Panel };

export interface State {
  language: Language;
  unit: HardnessUnit;
  selector: { gh: number; kh: number }; // ppm as CaCO3
  selectorCount: number;
  filters: Filters;
  activeTargets: string[];
  requireAllTargets: boolean;
  optimal: boolean;
  colour: ColourMode;
  panel: Panel;
  hovered: string | null; // network id
}

type Listener = (state: State, previous: State) => void;

export class Store {
  private listeners: Listener[] = [];
  constructor(public state: State) {}

  set(patch: Partial<State>) {
    const previous = this.state;
    this.state = { ...previous, ...patch };
    for (const l of this.listeners) l(this.state, previous);
  }

  subscribe(listener: Listener) {
    this.listeners.push(listener);
  }
}
