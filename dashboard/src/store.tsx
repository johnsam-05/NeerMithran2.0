// Live gateway state: loaded once over HTTP, then kept current over WebSocket.

import { createContext, useCallback, useContext, useEffect, useReducer, useRef, type ReactNode } from "react";
import { api, type Crops, type DemoState, type GatewayEvent, type Node, type Reading, type Status, type Weather, type Zone } from "./api";

interface State {
  loaded: boolean;
  error: string | null;
  connected: boolean;
  status: Status | null;
  weather: Weather | null;
  zones: Record<string, Zone>;
  nodes: Record<string, Node>;
  events: GatewayEvent[];
  crops: Crops;
  demo: DemoState | null;
}

type Action =
  | { type: "loaded"; data: Awaited<ReturnType<typeof api.overview>> }
  | { type: "error"; error: string }
  | { type: "connected"; value: boolean }
  | { type: "status"; data: Status }
  | { type: "weather"; data: Weather }
  | { type: "zone"; data: Zone }
  | { type: "zone_deleted"; data: { id: string } }
  | { type: "node"; data: Node }
  | { type: "node_deleted"; data: { id: string } }
  | { type: "reading"; data: Reading }
  | { type: "event"; data: GatewayEvent }
  | { type: "demo"; data: DemoState };

const initial: State = {
  loaded: false,
  error: null,
  connected: false,
  status: null,
  weather: null,
  zones: {},
  nodes: {},
  events: [],
  crops: {},
  demo: null,
};

const byId = <T extends { id: string }>(items: T[]) => Object.fromEntries(items.map((i) => [i.id, i]));

function reducer(state: State, action: Action): State {
  switch (action.type) {
    case "loaded":
      return {
        ...state,
        loaded: true,
        error: null,
        status: action.data.status,
        weather: action.data.weather,
        zones: byId(action.data.zones),
        nodes: byId(action.data.nodes),
        events: action.data.events,
        crops: action.data.crops,
        demo: action.data.demo,
      };
    case "error":
      return { ...state, error: action.error };
    case "connected":
      return { ...state, connected: action.value };
    case "status":
      return { ...state, status: action.data };
    case "weather":
      return { ...state, weather: action.data };
    case "zone":
      return { ...state, zones: { ...state.zones, [action.data.id]: action.data } };
    case "zone_deleted": {
      const { [action.data.id]: _gone, ...zones } = state.zones;
      return { ...state, zones };
    }
    case "node":
      return { ...state, nodes: { ...state.nodes, [action.data.id]: action.data } };
    case "node_deleted": {
      const { [action.data.id]: _gone, ...nodes } = state.nodes;
      return { ...state, nodes };
    }
    case "reading": {
      const node = state.nodes[action.data.node_id];
      if (!node) return state;
      return { ...state, nodes: { ...state.nodes, [node.id]: { ...node, latest: action.data } } };
    }
    case "demo":
      return { ...state, demo: action.data };
    case "event":
      if (state.events.some((e) => e.id === action.data.id)) return state;
      return { ...state, events: [action.data, ...state.events].slice(0, 200) };
  }
}

type ReadingListener = (reading: Reading) => void;

interface Store extends State {
  reload: () => Promise<void>;
  onReading: (listener: ReadingListener) => () => void;
}

const StoreContext = createContext<Store | null>(null);

export function StoreProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(reducer, initial);
  const listeners = useRef(new Set<ReadingListener>());

  const reload = useCallback(async () => {
    try {
      dispatch({ type: "loaded", data: await api.overview() });
    } catch (err) {
      dispatch({ type: "error", error: (err as Error).message || "Gateway unreachable" });
    }
  }, []);

  useEffect(() => {
    let socket: WebSocket | null = null;
    let retry: number | undefined;
    let keepAlive: number | undefined;
    let closed = false;

    const connect = () => {
      const scheme = location.protocol === "https:" ? "wss" : "ws";
      socket = new WebSocket(`${scheme}://${location.host}/ws`);
      socket.onopen = () => {
        dispatch({ type: "connected", value: true });
        reload(); // resync anything missed while disconnected
        keepAlive = window.setInterval(() => socket?.readyState === 1 && socket.send("ping"), 20000);
      };
      socket.onmessage = (msg) => {
        const action = JSON.parse(msg.data) as Action;
        dispatch(action);
        if (action.type === "reading") listeners.current.forEach((l) => l(action.data));
      };
      socket.onclose = () => {
        window.clearInterval(keepAlive);
        dispatch({ type: "connected", value: false });
        if (!closed) retry = window.setTimeout(connect, 2000);
      };
    };

    connect();
    return () => {
      closed = true;
      window.clearTimeout(retry);
      window.clearInterval(keepAlive);
      socket?.close();
    };
  }, [reload]);

  const onReading = useCallback((listener: ReadingListener) => {
    listeners.current.add(listener);
    return () => {
      listeners.current.delete(listener);
    };
  }, []);

  return <StoreContext.Provider value={{ ...state, reload, onReading }}>{children}</StoreContext.Provider>;
}

export function useStore(): Store {
  const store = useContext(StoreContext);
  if (!store) throw new Error("useStore must be used inside StoreProvider");
  return store;
}
