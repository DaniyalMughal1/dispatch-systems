import { duration, hhmm, km, windowLabel } from "@/lib/format";
import type { ProposalView, VehicleView } from "@/lib/model";

import type { Selection } from "../map/RouteMap";
import styles from "./Day.module.css";

interface Props {
  vehicle: VehicleView;
  view: ProposalView;
  onSelect: (s: Selection) => void;
}

export function VehicleDetail({ vehicle, view, onSelect }: Props) {
  const lane = vehicle.lane;
  const usable = Math.min(lane.shift[1], lane.availability[1]) - Math.max(lane.shift[0], lane.availability[0]);
  const differs = lane.shift[0] !== lane.availability[0] || lane.shift[1] !== lane.availability[1];
  const rides = lane.segments.filter((s) => s.kind === "ride");
  return (
    <div className={styles.detail}>
      <div className={styles.detailHead}>
        <span className={styles.swatchLarge} style={{ background: vehicle.color }} />
        <span className={styles.tripId}>{vehicle.unit.label}</span>
      </div>
      <p className={styles.muted}>
        {vehicle.unit.type === "wheelchair"
          ? `Wheelchair-accessible · ${vehicle.unit.wheelchair_positions} wheelchair positions · ${vehicle.unit.seats} seats`
          : `Standard vehicle · ${vehicle.unit.seats} seats`}
        {" · "}driver {lane.driver.replace("D-", "")}
      </p>
      <dl className={styles.kvList}>
        <div className={styles.kv}>
          <dt>Driver shift</dt>
          <dd className="mono">{windowLabel(lane.shift)}</dd>
        </div>
        {differs ? (
          <div className={styles.kv}>
            <dt>Vehicle available</dt>
            <dd className="mono">{windowLabel(lane.availability)}</dd>
          </div>
        ) : null}
        <div className={styles.kv}>
          <dt>Trips</dt>
          <dd className="mono">{vehicle.tripIds.length}</dd>
        </div>
        <div className={styles.kv}>
          <dt>Rider aboard</dt>
          <dd className="mono">
            {duration(vehicle.riderSeconds)}
            <span className={styles.muted}> · {usable > 0 ? Math.round((vehicle.riderSeconds / usable) * 100) : 0}% of the shift</span>
          </dd>
        </div>
        <div className={styles.kv}>
          <dt>Driving empty</dt>
          <dd className="mono">
            {duration(vehicle.emptySeconds)} · {km(vehicle.emptyMeters)}
          </dd>
        </div>
        <div className={styles.kv}>
          <dt>Waiting</dt>
          <dd className="mono">{duration(vehicle.waitSeconds)}</dd>
        </div>
      </dl>
      <p className={styles.blockNote}>
        Empty driving is reported, not optimized. The engine maximizes coverage, then minimizes lateness. Mileage is not
        one of its objectives yet.
      </p>
      <section className={styles.block}>
        <h4 className={styles.blockTitle}>Run sheet</h4>
        <ol className={styles.runSheet}>
          {rides.map((s) => {
            const trip = view.trips.get(s.trip!);
            return (
              <li key={s.trip}>
                <button onClick={() => onSelect({ vehicle: vehicle.id, trip: s.trip ?? null })}>
                  <span className="mono">{hhmm(s.start)}</span>
                  <span className={styles.runTrip}>{s.trip}</span>
                  <span className={styles.runRoute}>
                    {trip?.pickup.area} → {trip?.dropoff.label.split(" · ")[0]}
                  </span>
                  {trip?.wheelchair ? <span className={styles.wcTag}>WC</span> : null}
                </button>
              </li>
            );
          })}
          {rides.length === 0 ? <li className={styles.muted}>No trips assigned.</li> : null}
        </ol>
      </section>
    </div>
  );
}
