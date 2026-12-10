import type { ReactNode } from "react";
import { useSimTime } from "../lib/clock";
import { hhmmss, num, title } from "../lib/format";
import { riderColor } from "../lib/theme";
import { orderAt, planAt, riderStateAt, type RunIndex } from "../lib/timeline";
import type { Selection } from "../map/layers";
import { Button, label, mono, Square } from "./ui";

type Props = {
  index: RunIndex;
  selection: NonNullable<Selection>;
  onSelect: (s: Selection) => void;
  follow: boolean;
  onFollow: (f: boolean) => void;
};

function Row({ k, children }: { k: string; children: ReactNode }) {
  return (
    <div className="flex justify-between gap-4 border-b border-hair py-1">
      <dt className={label}>{k}</dt>
      <dd className={`${mono} text-right text-xs`}>{children}</dd>
    </div>
  );
}

const storeName = (index: RunIndex, id: number) => index.stores.get(id)?.name ?? "–";

function Rider({ index, id, onSelect, follow, onFollow, t }: Omit<Props, "selection"> & { id: number; t: number }) {
  const trip = index.trips.get(id)!;
  const plan = planAt(index, id, t);
  const bag = index.orderList.filter((o) => {
    const now = orderAt(o, t);
    return now?.rider === id && now.phase === "picked_up";
  }).length;
  return (
    <>
      <dl>
        <Row k="State">{title(riderStateAt(index, id, t))}</Row>
        <Row k="Home store">{storeName(index, trip.home_store_id)}</Row>
        <Row k="Orders in bag">{bag}</Row>
      </dl>
      <h3 className={`${label} mt-2`}>Next stops, as driven</h3>
      {plan.length === 0 ? (
        <p className="py-1 text-xs text-muted">Nothing assigned.</p>
      ) : (
        <ol className="max-h-32 overflow-y-auto">
          {plan.map((s) => (
            <li key={`${s.kind}${s.orderId}`}>
              <button
                type="button"
                onClick={() => onSelect({ kind: "order", id: s.orderId })}
                className="flex w-full justify-between py-0.5 text-xs hover:text-signal"
              >
                <span>{s.kind === "pickup" ? "Pick up" : "Drop"} order {s.orderId}</span>
                <span className={mono}>{hhmmss(s.at)}</span>
              </button>
            </li>
          ))}
        </ol>
      )}
      <Button className="mt-2 w-full" aria-pressed={follow} onClick={() => onFollow(!follow)}>
        {follow ? "Stop following" : "Follow rider"}
      </Button>
    </>
  );
}

function OrderDetail({ index, id, onSelect, t }: { index: RunIndex; id: number; onSelect: (s: Selection) => void; t: number }) {
  const track = index.orders.get(id)!;
  const o = track.order;
  const now = orderAt(track, t);
  if (!now) return <p className="text-xs text-muted">Not placed yet at this time. It arrives at {hhmmss(o.created_at)}.</p>;
  // only show what has already happened at the playback time
  const happened = (phase: string) => track.changes.find((c) => c.phase === phase && c.t <= t)?.t;
  const picked = happened("picked_up");
  const delivered = happened("delivered");
  const when = (x: number | undefined) => (x == null ? "–" : hhmmss(x));
  return (
    <>
      <dl>
        <Row k="Status">
          <span className={now.atRisk ? "text-late" : ""}>
            {title(now.phase)}
            {now.atRisk ? ", at risk" : ""}
          </span>
        </Row>
        <Row k="Store">{storeName(index, o.store_id)}</Row>
        <Row k="Zone">{title(o.zone)}</Row>
        <Row k="Placed">{hhmmss(o.created_at)}</Row>
        <Row k="Promised by">{hhmmss(o.deadline)}</Row>
        <Row k="Prep time">{num(o.prep_s, 0, " s")}</Row>
        <Row k="Picked up">{when(picked)}</Row>
        <Row k="Delivered">{when(delivered)}</Row>
        {delivered != null && <Row k="Took">{num((delivered - o.created_at) / 60, 1, " min")}</Row>}
        {now.phase === "failed" && <Row k="Reason">{title(o.fail_reason ?? "unknown")}</Row>}
      </dl>
      {now.rider != null && (
        <Button className="mt-2 w-full" onClick={() => onSelect({ kind: "rider", id: now.rider! })}>
          Show rider {now.rider}
        </Button>
      )}
    </>
  );
}

export function DetailCard(props: Props) {
  const t = useSimTime(1);
  const { index, selection, onSelect } = props;
  const known = selection.kind === "rider" ? index.trips.has(selection.id) : index.orders.has(selection.id);
  if (!known) return null;
  return (
    <div data-testid="detail-card" className="enter w-64 rounded-sm border border-hair bg-panel p-3">
      <div className="mb-2 flex items-center justify-between">
        <h2 className="flex items-center gap-2 font-cond text-sm font-semibold uppercase tracking-[0.14em]">
          {selection.kind === "rider" && <Square color={riderColor(selection.id)} size={10} />}
          {selection.kind} {selection.id}
        </h2>
        <button type="button" aria-label="Close details" onClick={() => onSelect(null)} className="px-1 text-muted hover:text-ink">
          ✕
        </button>
      </div>
      {selection.kind === "rider" ? (
        <Rider {...props} id={selection.id} t={t} />
      ) : (
        <OrderDetail index={index} id={selection.id} onSelect={onSelect} t={t} />
      )}
    </div>
  );
}
