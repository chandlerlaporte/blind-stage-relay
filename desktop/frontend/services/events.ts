/** WebSocket event stream from the backend with automatic reconnect. */
export interface BackendEvent { type: string; ts?: number; data: Record<string, unknown> }

export class EventStream {
  private ws: WebSocket | null = null;
  private listeners = new Set<(e: BackendEvent) => void>();
  private stateListeners = new Set<(connected: boolean) => void>();
  private retry = 0;
  private closed = false;
  private timer: ReturnType<typeof setTimeout> | null = null;

  constructor(private url: string) {}

  connect(): void {
    this.closed = false;
    try {
      this.ws = new WebSocket(this.url);
    } catch {
      this.schedule();
      return;
    }
    this.ws.onopen = () => {
      this.retry = 0;
      this.stateListeners.forEach((l) => l(true));
    };
    this.ws.onmessage = (m) => {
      try {
        const ev = JSON.parse(String(m.data)) as BackendEvent;
        if (ev.type !== "ping") this.listeners.forEach((l) => l(ev));
      } catch {
        /* ignore malformed */
      }
    };
    this.ws.onclose = () => {
      this.stateListeners.forEach((l) => l(false));
      if (!this.closed) this.schedule();
    };
    this.ws.onerror = () => this.ws?.close();
  }

  private schedule(): void {
    this.retry = Math.min(this.retry + 1, 6);
    this.timer = setTimeout(() => this.connect(), 300 * 2 ** this.retry);
  }

  on(cb: (e: BackendEvent) => void): () => void {
    this.listeners.add(cb);
    return () => this.listeners.delete(cb);
  }

  onState(cb: (connected: boolean) => void): () => void {
    this.stateListeners.add(cb);
    return () => this.stateListeners.delete(cb);
  }

  close(): void {
    this.closed = true;
    if (this.timer) clearTimeout(this.timer);
    this.ws?.close();
  }
}
