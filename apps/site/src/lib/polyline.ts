/** Decode a Google-format encoded polyline (precision 5), as returned by OSRM. Returns [lng, lat]. */
export function decodePolyline(encoded: string, precision = 5): [number, number][] {
  const factor = 10 ** precision;
  const points: [number, number][] = [];
  let index = 0;
  let lat = 0;
  let lng = 0;
  while (index < encoded.length) {
    for (const axis of [0, 1] as const) {
      let result = 0;
      let shift = 0;
      let byte: number;
      do {
        byte = encoded.charCodeAt(index++) - 63;
        result |= (byte & 0x1f) << shift;
        shift += 5;
      } while (byte >= 0x20);
      const delta = result & 1 ? ~(result >> 1) : result >> 1;
      if (axis === 0) lat += delta;
      else lng += delta;
    }
    points.push([lng / factor, lat / factor]);
  }
  return points;
}

/** Point at fraction t (0..1) along a polyline, by distance. */
export function pointAlong(line: [number, number][], t: number): [number, number] {
  if (line.length === 0) return [0, 0];
  if (line.length === 1 || t <= 0) return line[0]!;
  if (t >= 1) return line[line.length - 1]!;
  const lengths: number[] = [];
  let total = 0;
  for (let i = 1; i < line.length; i++) {
    const [x1, y1] = line[i - 1]!;
    const [x2, y2] = line[i]!;
    const d = Math.hypot((x2 - x1) * Math.cos((y1 * Math.PI) / 180), y2 - y1);
    lengths.push(d);
    total += d;
  }
  let target = t * total;
  for (let i = 0; i < lengths.length; i++) {
    const d = lengths[i]!;
    if (target <= d && d > 0) {
      const [x1, y1] = line[i]!;
      const [x2, y2] = line[i + 1]!;
      const f = target / d;
      return [x1 + (x2 - x1) * f, y1 + (y2 - y1) * f];
    }
    target -= d;
  }
  return line[line.length - 1]!;
}
