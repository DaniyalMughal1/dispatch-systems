import { PYODIDE_INDEX_URL } from "./config";
import type { ChallengeEvaluation } from "./contract";

export type ValidatorStatus =
  | { state: "idle" }
  | { state: "loading"; message: string }
  | { state: "ready"; python: string; seconds: number; files: string[] }
  | { state: "error"; message: string };

export interface Validator {
  evaluate(lanes: Record<string, string[]>): Promise<{ result: ChallengeEvaluation; ms: number }>;
  dispose(): void;
}

/** Start the in-browser Python validator (a Web Worker running Pyodide). */
export function startValidator(onStatus: (status: ValidatorStatus) => void): Validator {
  const worker = new Worker("/validator-worker.js");
  let nextId = 1;
  const pending = new Map<number, { resolve: (v: { result: ChallengeEvaluation; ms: number }) => void; reject: (e: Error) => void }>();
  worker.onmessage = (event: MessageEvent) => {
    const message = event.data;
    if (message.type === "progress") onStatus({ state: "loading", message: message.message });
    else if (message.type === "ready") onStatus({ state: "ready", python: message.python, seconds: message.seconds, files: message.files });
    else if (message.type === "error") onStatus({ state: "error", message: message.message });
    else if (message.type === "result") {
      pending.get(message.id)?.resolve({ result: message.result as ChallengeEvaluation, ms: message.ms });
      pending.delete(message.id);
    } else if (message.type === "result-error") {
      pending.get(message.id)?.reject(new Error(message.message));
      pending.delete(message.id);
    }
  };
  worker.onerror = () => onStatus({ state: "error", message: "The validator worker failed to start." });
  onStatus({ state: "loading", message: "Starting" });
  worker.postMessage({ type: "init", indexURL: PYODIDE_INDEX_URL });
  return {
    evaluate(lanes) {
      const id = nextId++;
      return new Promise((resolve, reject) => {
        pending.set(id, { resolve, reject });
        worker.postMessage({ type: "evaluate", id, lanes });
      });
    },
    dispose() {
      worker.terminate();
      for (const p of pending.values()) p.reject(new Error("disposed"));
      pending.clear();
    },
  };
}
