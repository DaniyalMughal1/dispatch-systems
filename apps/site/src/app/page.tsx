import { Challenge } from "@/components/challenge/Challenge";
import { DispatchDay } from "@/components/day/DispatchDay";
import { Architecture } from "@/components/envelope/Architecture";
import { Envelope } from "@/components/envelope/Envelope";
import { SiteFooter } from "@/components/site/SiteFooter";
import { SiteHeader } from "@/components/site/SiteHeader";
import styles from "@/components/site/Site.module.css";
import { DEMO_API_URL } from "@/lib/config";
import { localEpoch, loadDemoData } from "@/lib/data";
import { dayLabel, seconds } from "@/lib/format";

export default async function Home() {
  const { day, challenge, envelope, geometry } = await loadDemoData();
  const b = day.baseline;
  const solve = b.solver.phase_a.seconds + b.solver.phase_b.seconds;
  const wheelchairTrips = day.scenario.request.trips.filter((t) => t.wheelchair > 0).length;
  const startTime = localEpoch(day.scenario.operating_day, "09:00", day.scenario.timezone);

  return (
    <>
      <SiteHeader />
      <main id="top" className={styles.main}>
        <section className={styles.intro}>
          <div className={styles.introText}>
          <p className={styles.eyebrow}>Interactive engineering demo · synthetic data</p>
          <h1 className={styles.h1}>
            Constraint-programming dispatch for accessible transportation, with the proof attached.
          </h1>
          <p className={styles.lede}>
            A real OR-Tools CP-SAT engine assigns {b.metrics.total_trip_count} synthetic medical and wheelchair trips
            across Toronto to {day.scenario.fleet.length} vehicles under 13 hard constraints. It proves it placed as many
            as possible, re-checks every assignment with an independent validator, and gives a typed reason for every trip
            it could not place.
          </p>
          </div>
          <dl className={styles.facts}>
            <div>
              <dt>Placed</dt>
              <dd>
                <span className="num">{b.metrics.scheduled_count}</span>
                <span className={styles.factOf}>/{b.metrics.total_trip_count} trips</span>
              </dd>
              <p>Proven maximum: the bound equals the objective</p>
            </div>
            <div>
              <dt>CP-SAT</dt>
              <dd className="num">{seconds(solve)}</dd>
              <p>Two exact phases, 1 worker, fixed seed</p>
            </div>
            <div>
              <dt>Violations</dt>
              <dd className="num">{b.validation.violations.length}</dd>
              <p>Independent validator, {b.validation.assignments_checked} assignments</p>
            </div>
            <div>
              <dt>Road network</dt>
              <dd>OSRM</dd>
              <p>Travel times and routes on OpenStreetMap</p>
            </div>
          </dl>
        </section>

        <section id="dispatch-a-day" className={styles.section}>
          <header className={styles.sectionHead}>
            <div>
              <p className={styles.eyebrow}>Dispatch a Day</p>
              <h2 className={styles.h2}>
                {dayLabel(day.scenario.operating_day)} in Toronto: {b.metrics.total_trip_count} trips,{" "}
                {wheelchairTrips} in wheelchairs, {day.scenario.fleet.length} vehicles
              </h2>
            </div>
            <p className={styles.sectionNote}>
              Inspect any trip or vehicle, then change the day with one of the engine&apos;s typed what-if edits. Every
              plan on this page was produced by the engine; nothing is animated into place.
            </p>
          </header>
          <DispatchDay day={day} geometry={geometry} startTime={startTime} />
        </section>

        <section id="challenge" className={styles.section}>
          <header className={styles.sectionHead}>
            <div>
              <p className={styles.eyebrow}>You vs. CP-SAT</p>
              <h2 className={styles.h2}>
                Dispatch {challenge.scenario.request.trips.length} trips with {challenge.scenario.fleet.length} vans
                yourself
              </h2>
            </div>
            <p className={styles.sectionNote}>
              Assign and order trips by hand. The same independent validator that guards the engine checks every move,
              running in your browser. Then compare with the solver&apos;s proven optimum.
            </p>
          </header>
          <Challenge payload={challenge} geometry={geometry} />
        </section>

        <section id="envelope" className={styles.section}>
          <header className={styles.sectionHead}>
            <div>
              <p className={styles.eyebrow}>The Envelope</p>
              <h2 className={styles.h2}>Where exact optimization holds, and where it stops</h2>
            </div>
            <p className={styles.sectionNote}>
              {envelope.runs.length} recorded benchmark runs. The engine never returns an unproven schedule, so the limit is
              published rather than hidden.
            </p>
          </header>
          <Envelope payload={envelope} />
        </section>

        <section id="architecture" className={styles.section}>
          <Architecture day={day} />
        </section>
      </main>
      <SiteFooter provenance={day.provenance} liveConfigured={Boolean(DEMO_API_URL)} />
    </>
  );
}
