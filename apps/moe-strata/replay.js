const GiB = 1024 ** 3;
const keyOf = (layer, expert) => layer + ":" + expert;

export function simulate(profile, workload, layerBytes, gib, policy) {
  const capacity = gib * GiB;
  const resident = new Map();
  let used = 0;
  let transferred = 0;
  let hit = 0;
  let miss = 0;
  if (policy === "profile") {
    const frequency = new Map();
    for (const [layer, ids] of profile) {
      for (const id of ids) {
        const key = keyOf(layer, id);
        const entry = frequency.get(key) ?? {bytes: layerBytes[layer], count: 0};
        entry.count += 1;
        frequency.set(key, entry);
      }
    }
    const ranked = [...frequency].sort((a, b) => b[1].count - a[1].count || a[0].localeCompare(b[0]));
    for (const [key, {bytes}] of ranked) {
      if (used + bytes <= capacity) {
        resident.set(key, bytes);
        used += bytes;
      }
    }
  }
  for (const [layer, ids] of workload) {
    for (const id of ids) {
      const key = keyOf(layer, id);
      const bytes = layerBytes[layer];
      if (resident.has(key)) {
        hit += 1;
        if (policy === "lru") {
          resident.delete(key);
          resident.set(key, bytes);
        }
        continue;
      }
      miss += 1;
      transferred += bytes;
      if (policy !== "lru" || bytes > capacity) continue;
      while (used + bytes > capacity) {
        const oldest = resident.keys().next().value;
        used -= resident.get(oldest);
        resident.delete(oldest);
      }
      resident.set(key, bytes);
      used += bytes;
    }
  }
  return {hit, miss, gibTransferred: transferred / GiB, gibResident: used / GiB};
}
