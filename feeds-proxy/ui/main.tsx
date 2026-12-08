import "./main.css";
import React from "react";
import { createRoot } from "react-dom/client";
import { flushSync } from "react-dom";
import { Badge } from "@openai/apps-sdk-ui/components/Badge";
import { Button } from "@openai/apps-sdk-ui/components/Button";

const roots = new WeakMap<HTMLElement, ReturnType<typeof createRoot>>();
/** Reuse one React root per controller-owned mount. */
function render(node: HTMLElement, view: React.ReactNode) {
  let root = roots.get(node);
  if (!root) {
    root = createRoot(node);
    roots.set(node, root);
  }
  flushSync(() => root.render(view));
}

// UI only. Reader owns selection, RPCs, persistence and retry semantics.
type Actions = { count: number; useDisabled: boolean; clearDisabled: boolean; sendDisabled: boolean; sendVisible: boolean; onUse: () => void; onClear: () => void; onSend: () => void };
const feedseekUI = {
  coverage(node: HTMLElement, count: number, details: string, limited: boolean) {
    render(node, <><Badge size="md">{count}</Badge>{limited && <Badge color="warning" size="md">Coverage limited</Badge>}{details && <span>{details}</span>}</>);
  },
  actions(node: HTMLElement, { count, useDisabled, clearDisabled, sendDisabled, sendVisible, onUse, onClear, onSend }: Actions) {
    render(node, <>
      <Button color="primary" id="use" size="2xl" disabled={useDisabled} onClick={onUse}>Use selection ({count}/20)</Button>
      <Button id="clear" color="secondary" variant="outline" size="2xl" disabled={clearDisabled} onClick={onClear}>Clear selection</Button>
      {sendVisible && <Button id="send" color="secondary" variant="soft" size="2xl" disabled={sendDisabled} onClick={onSend}>Send to chat</Button>}
    </>);
  },
};

Object.assign(window, { feedseekUI });

