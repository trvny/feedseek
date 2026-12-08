import "./main.css";
import React from "react";
import { createRoot } from "react-dom/client";
import { flushSync } from "react-dom";
import { Badge } from "@openai/apps-sdk-ui/components/Badge";
import { Button } from "@openai/apps-sdk-ui/components/Button";

const roots = new WeakMap();
/** Reuse one React root per controller-owned mount. */
function render(node, view) {
  let root = roots.get(node);
  if (!root) {
    root = createRoot(node);
    roots.set(node, root);
  }
  flushSync(() => root.render(view));
}

// UI only. Reader owns selection, RPCs, persistence and retry semantics.
window.feedseekUI = {
  coverage(node, count, details, limited) {
    render(node, <><Badge size="md">{count}</Badge>{limited && <Badge color="warning" size="md">Coverage limited</Badge>}{details && <span>{details}</span>}</>);
  },
  actions(node, { count, useDisabled, clearDisabled, sendDisabled, sendVisible, onUse, onClear, onSend }) {
    render(node, <>
      <Button id="use" size="2xl" disabled={useDisabled} onClick={onUse}>Use selection ({count}/20)</Button>
      <Button id="clear" color="secondary" variant="outline" size="2xl" disabled={clearDisabled} onClick={onClear}>Clear selection</Button>
      {sendVisible && <Button id="send" color="secondary" variant="soft" size="2xl" disabled={sendDisabled} onClick={onSend}>Send to chat</Button>}
    </>);
  },
};
