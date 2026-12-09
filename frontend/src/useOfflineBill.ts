import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { BOOT_OFFLINE_KEY, isNetworkError, planSync, readServerBill, writeDraft, writeServerBill, type SyncOp } from "./offline";
import type { Bill } from "./types";

async function applyOp(op: SyncOp): Promise<void> {
  if (op.op === "customer") await api.setCustomer(op.customer);
  else if (op.op === "delete") await api.removeLine(op.id);
  else if (op.op === "patch") {
    await api.setRate(op.id, {
      qty: op.qty,
      unit_price: op.unit_price,
      discount_kind: op.discount_kind,
      discount_value: op.discount_value,
    });
  } else if (op.op === "adjust") {
    await api.setAdjustments({
      discount_kind: op.discount_kind,
      discount_value: op.discount_value,
      gst_mode: op.gst_mode,
      tax_split: op.tax_split,
      shop_state: op.shop_state,
    });
  } else await api.choose({ item_id: op.item_id, qty: op.qty, unit: op.unit, heard: op.heard });
}

/**
 * Keeps the open bill on the device. While offline, edits stay local and
 * are sent, in order, the next time a request succeeds.
 */
export function useOfflineBill(bill: Bill, onBill: (bill: Bill) => void) {
  const bootOffline = useRef(readBootOffline());
  const [browserOnline, setBrowserOnline] = useState(() => navigator.onLine);
  const [forcedOffline, setForcedOffline] = useState(() => !navigator.onLine || bootOffline.current);
  const [local, setLocal] = useState<Bill | null>(() => (!navigator.onLine || bootOffline.current ? bill : null));
  const [syncing, setSyncing] = useState(false);
  const serverRef = useRef<Bill>(readServerBill() ?? bill);
  const localRef = useRef<Bill | null>(local);
  const flushing = useRef(false);
  localRef.current = local;
  const online = browserOnline && !forcedOffline;

  useEffect(() => {
    if (browserOnline && bootOffline.current) setForcedOffline(false);
    // The flag only decides the first paint. A later successful sync clears it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const goOn = () => {
      setBrowserOnline(true);
      setForcedOffline(false);
    };
    const goOff = () => {
      setBrowserOnline(false);
      setLocal((current) => current ?? serverRef.current);
    };
    window.addEventListener("online", goOn);
    window.addEventListener("offline", goOff);
    return () => {
      window.removeEventListener("online", goOn);
      window.removeEventListener("offline", goOff);
    };
  }, []);

  useEffect(() => {
    if (!online || local) return;
    serverRef.current = bill;
    writeServerBill(bill);
  }, [bill, online, local]);

  useEffect(() => {
    writeDraft(local ?? bill);
  }, [bill, local]);

  useEffect(() => {
    if (!online || !local || flushing.current) return;
    const snapshot = local;
    flushing.current = true;
    setSyncing(true);
    void (async () => {
      try {
        const ops = planSync(serverRef.current, snapshot);
        for (const op of ops) await applyOp(op);
        const fresh = await api.bill();
        serverRef.current = fresh;
        writeServerBill(fresh);
        clearBootOffline();
        onBill(fresh);
        setLocal((current) => (current === snapshot ? null : current));
      } catch (error) {
        if (isNetworkError(error)) setForcedOffline(true);
      } finally {
        flushing.current = false;
        setSyncing(false);
      }
    })();
  }, [online, local, onBill]);

  async function commit(run: () => Promise<Bill>, edit: (current: Bill) => Bill): Promise<void> {
    const base = localRef.current ?? serverRef.current;
    if (!online) {
      setLocal(edit(base));
      return;
    }
    try {
      const next = await run();
      onBill(next);
      serverRef.current = next;
      writeServerBill(next);
      clearBootOffline();
      setLocal(null);
    } catch (error) {
      if (!isNetworkError(error)) throw error;
      setForcedOffline(true);
      setLocal(edit(base));
    }
  }

  return { bill: local ?? bill, online, syncing, commit };
}

function readBootOffline(): boolean {
  try {
    return sessionStorage.getItem(BOOT_OFFLINE_KEY) === "1";
  } catch {
    return false;
  }
}

function clearBootOffline(): void {
  try {
    sessionStorage.removeItem(BOOT_OFFLINE_KEY);
  } catch {
    /* ignore */
  }
}
